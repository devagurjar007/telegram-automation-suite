"""Owner bootstrap, RBAC seeding, login, TOTP 2FA, sessions, and Control Bot magic links."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher
from app.core.rbac import DEFAULT_ROLES
from app.core.security import (
    build_totp_uri,
    constant_time_equals,
    generate_opaque_token,
    generate_totp_secret,
    hash_password,
    hash_token,
    needs_password_rehash,
    verify_password,
    verify_totp_code,
)
from app.db.base import utcnow
from app.models.system import (
    MagicLoginToken,
    OwnerSettings,
    StaffPermission,
    StaffRole,
    StaffSession,
    StaffUser,
)
from app.repositories.staff_repo import StaffRepository
from app.schemas.auth import StaffUserOut
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


def serialize_staff_user(user: StaffUser) -> StaffUserOut:
    role = user.role
    permissions = sorted({p.permission_code for p in role.permissions}) if role else []
    if user.is_owner:
        # Owner always possesses every permission
        from app.core.rbac import Permission

        permissions = sorted(p.value for p in Permission)
    return StaffUserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        telegram_user_id=user.telegram_user_id,
        role_slug=role.slug if role else "unknown",
        role_name=role.name if role else "Unknown",
        is_owner=user.is_owner,
        is_active=user.is_active,
        totp_enabled=user.totp_enabled,
        permissions=permissions,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


async def bootstrap_owner_and_roles(session: AsyncSession, settings: Settings) -> StaffUser | None:
    """Idempotently seed default roles, singleton owner_settings, and primary owner account."""
    repo = StaffRepository(session)

    # 1. Seed system roles and permissions
    for slug, meta in DEFAULT_ROLES.items():
        role = await repo.get_role_by_slug(slug)
        if role is None:
            role = StaffRole(
                slug=slug,
                name=str(meta["name"]),
                description=str(meta["description"]),
                is_system=bool(meta["is_system"]),
            )
            session.add(role)
            await session.flush()

        existing_codes = {
            row[0]
            for row in (
                await session.execute(
                    select(StaffPermission.permission_code).where(
                        StaffPermission.role_id == role.id
                    )
                )
            ).all()
        }
        for perm in meta["permissions"]:  # type: ignore[union-attr]
            if perm not in existing_codes:
                session.add(StaffPermission(role_id=role.id, permission_code=perm))

    await session.flush()

    # 2. Seed singleton owner_settings anchored to OWNER_TELEGRAM_ID
    owner_settings = await repo.get_owner_settings()
    if owner_settings is None:
        owner_settings = OwnerSettings(
            id=1,
            owner_telegram_id=settings.owner_telegram_id,
            owner_display_name=settings.owner_display_name,
            default_timezone=settings.default_timezone,
            default_language=settings.default_language,
            update_retention_days=settings.update_retention_days,
        )
        session.add(owner_settings)
    elif owner_settings.owner_telegram_id != settings.owner_telegram_id:
        logger.warning(
            "Database owner_telegram_id differs from env OWNER_TELEGRAM_ID; keeping DB immutable anchor"
        )

    # 3. Bootstrap primary owner user if missing
    owner = await repo.get_primary_owner()
    if owner is None:
        owner_role = await repo.get_role_by_slug("owner")
        assert owner_role is not None
        raw_pw = settings.owner_bootstrap_password.get_secret_value()
        if not raw_pw:
            raw_pw = generate_opaque_token(24)
            logger.warning(
                "OWNER_BOOTSTRAP_PASSWORD is unset; created random initial password. "
                "Use /login in the Owner Control Bot or set OWNER_BOOTSTRAP_PASSWORD before first boot."
            )
        owner = StaffUser(
            email=settings.owner_email.lower().strip(),
            display_name=settings.owner_display_name,
            password_hash=hash_password(raw_pw),
            telegram_user_id=settings.owner_telegram_id,
            role_id=owner_role.id,
            is_owner=True,
            is_active=True,
        )
        session.add(owner)
        await session.flush()
        await AuditService(session).log(
            action="system.owner_bootstrapped",
            target_type="staff_user",
            target_id=str(owner.id),
            actor_telegram_id=settings.owner_telegram_id,
            actor_label="system",
            details={"email": owner.email},
        )

    await session.commit()
    return owner


class AuthService:
    def __init__(self, session: AsyncSession, settings: Settings, cipher: SecretCipher) -> None:
        self.session = session
        self.settings = settings
        self.cipher = cipher
        self.repo = StaffRepository(session)
        self.audit = AuditService(session)

    async def create_session(
        self,
        user: StaffUser,
        *,
        auth_method: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[str, str, StaffSession]:
        raw_session = generate_opaque_token(32)
        raw_csrf = generate_opaque_token(24)
        expires_at = utcnow() + timedelta(seconds=self.settings.session_ttl_seconds)

        sess = StaffSession(
            staff_user_id=user.id,
            session_token_hash=hash_token(raw_session),
            csrf_token_hash=hash_token(raw_csrf),
            auth_method=auth_method,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:512] or None,
            expires_at=expires_at,
        )
        user.last_login_at = utcnow()
        self.session.add(sess)
        await self.session.flush()
        return raw_session, raw_csrf, sess

    async def login_password(
        self,
        *,
        email: str,
        password: str,
        totp_code: str | None,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[StaffUser, str, str]:
        user = await self.repo.get_user_by_email(email)
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            await self.audit.log(
                action="auth.login_failed",
                target_type="staff_user",
                target_id=email.lower().strip(),
                actor_label=email.lower().strip(),
                details={"reason": "invalid_credentials"},
                ip_address=ip_address,
            )
            await self.session.commit()
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )

        if user.totp_enabled:
            if not totp_code or not user.totp_secret_encrypted:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Two-factor authentication code required",
                )
            secret = self.cipher.decrypt(user.totp_secret_encrypted)
            if not verify_totp_code(secret, totp_code):
                await self.audit.log(
                    action="auth.login_failed",
                    target_type="staff_user",
                    target_id=str(user.id),
                    actor=user,
                    details={"reason": "invalid_totp"},
                    ip_address=ip_address,
                )
                await self.session.commit()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid two-factor authentication code",
                )

        if needs_password_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        raw_session, raw_csrf, _ = await self.create_session(
            user, auth_method="password", ip_address=ip_address, user_agent=user_agent
        )
        await self.audit.log(
            action="auth.login_succeeded",
            target_type="staff_user",
            target_id=str(user.id),
            actor=user,
            details={"method": "password", "totp": user.totp_enabled},
            ip_address=ip_address,
        )
        await self.session.commit()
        return user, raw_session, raw_csrf

    async def issue_owner_magic_link_token(self, owner_telegram_id: int) -> str:
        """Issued strictly by the Owner Control Bot after numeric ID verification."""
        if owner_telegram_id != self.settings.owner_telegram_id:
            raise PermissionError("Only the primary owner can request a Control Bot login link")
        owner = await self.repo.get_primary_owner()
        if owner is None or not owner.is_active:
            raise ValueError("Primary owner account is not initialized")

        raw_token = generate_opaque_token(32)
        record = MagicLoginToken(
            staff_user_id=owner.id,
            token_hash=hash_token(raw_token),
            expires_at=utcnow() + timedelta(minutes=5),
        )
        self.session.add(record)
        await self.audit.log(
            action="auth.magic_link_issued",
            target_type="staff_user",
            target_id=str(owner.id),
            actor=owner,
            actor_telegram_id=owner_telegram_id,
            details={"ttl_minutes": 5},
        )
        await self.session.commit()
        return raw_token

    async def consume_magic_link(
        self,
        *,
        raw_token: str,
        ip_address: str | None,
        user_agent: str | None,
    ) -> tuple[StaffUser, str, str]:
        record = await self.repo.get_magic_token_by_hash(hash_token(raw_token))
        if (
            record is None
            or record.used_at is not None
            or _ensure_aware(record.expires_at) < utcnow()
        ):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Login link is invalid or expired",
            )
        user = await self.repo.get_user_by_id(record.staff_user_id)
        if user is None or not user.is_active or not user.is_owner:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Magic login is restricted to the active primary owner",
            )

        record.used_at = utcnow()
        raw_session, raw_csrf, _ = await self.create_session(
            user, auth_method="control_bot_magic_link", ip_address=ip_address, user_agent=user_agent
        )
        await self.audit.log(
            action="auth.login_succeeded",
            target_type="staff_user",
            target_id=str(user.id),
            actor=user,
            details={"method": "control_bot_magic_link"},
            ip_address=ip_address,
        )
        await self.session.commit()
        return user, raw_session, raw_csrf

    async def validate_session(
        self, raw_session_token: str
    ) -> tuple[StaffUser, StaffSession] | None:
        if not raw_session_token:
            return None
        sess = await self.repo.get_session_by_hash(hash_token(raw_session_token))
        if (
            sess is None
            or sess.revoked_at is not None
            or _ensure_aware(sess.expires_at) < utcnow()
        ):
            return None
        user = await self.repo.get_user_by_id(sess.staff_user_id)
        if user is None or not user.is_active:
            return None
        return user, sess

    def verify_csrf(self, sess: StaffSession, csrf_header: str) -> bool:
        if not csrf_header:
            return False
        return constant_time_equals(sess.csrf_token_hash, hash_token(csrf_header))

    async def revoke_session(self, sess: StaffSession, actor: StaffUser, ip_address: str | None) -> None:
        sess.revoked_at = utcnow()
        await self.audit.log(
            action="auth.logout",
            target_type="staff_session",
            target_id=str(sess.id),
            actor=actor,
            ip_address=ip_address,
        )
        await self.session.commit()

    async def begin_totp_setup(self, user: StaffUser) -> tuple[str, str]:
        secret = generate_totp_secret()
        user.totp_secret_encrypted = self.cipher.encrypt(secret)
        user.totp_enabled = False
        await self.session.commit()
        return secret, build_totp_uri(secret, user.email)

    async def enable_totp(self, user: StaffUser, code: str, ip_address: str | None) -> None:
        if not user.totp_secret_encrypted:
            raise HTTPException(status_code=400, detail="Start TOTP setup first")
        secret = self.cipher.decrypt(user.totp_secret_encrypted)
        if not verify_totp_code(secret, code):
            raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code")
        user.totp_enabled = True
        await self.audit.log(
            action="auth.totp_enabled",
            target_type="staff_user",
            target_id=str(user.id),
            actor=user,
            ip_address=ip_address,
        )
        await self.session.commit()

    async def disable_totp(self, user: StaffUser, code: str, ip_address: str | None) -> None:
        if not user.totp_enabled or not user.totp_secret_encrypted:
            return
        secret = self.cipher.decrypt(user.totp_secret_encrypted)
        if not verify_totp_code(secret, code):
            raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code")
        user.totp_enabled = False
        user.totp_secret_encrypted = None
        await self.audit.log(
            action="auth.totp_disabled",
            target_type="staff_user",
            target_id=str(user.id),
            actor=user,
            ip_address=ip_address,
        )
        await self.session.commit()
