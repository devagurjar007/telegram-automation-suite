"""Shared FastAPI dependencies: session auth, CSRF enforcement, RBAC guards, client IP."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.core.crypto import SecretCipher
from app.core.rbac import has_permission
from app.db.session import get_db
from app.models.system import StaffSession, StaffUser
from app.services.auth_service import AuthService

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


@dataclass
class AuthContext:
    user: StaffUser
    session: StaffSession
    permissions: set[str]


def get_app_settings(request: Request) -> Settings:
    return getattr(request.app.state, "settings", None) or get_settings()


def get_cipher(request: Request) -> SecretCipher:
    cipher = getattr(request.app.state, "cipher", None)
    if cipher is None:
        settings = get_app_settings(request)
        cipher = SecretCipher(settings.encryption_keys_list)
    return cipher


def get_client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else None


async def get_auth_context(
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> AuthContext:
    raw_token = request.cookies.get(settings.cookie_name, "")
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    auth_svc = AuthService(db, settings, cipher)
    validated = await auth_svc.validate_session(raw_token)
    if validated is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )
    user, sess = validated

    if request.method.upper() not in SAFE_METHODS:
        csrf_header = request.headers.get("x-csrf-token", "")
        if not auth_svc.verify_csrf(sess, csrf_header):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or missing CSRF token",
            )

    granted = {p.permission_code for p in (user.role.permissions if user.role else [])}
    return AuthContext(user=user, session=sess, permissions=granted)


def require_permission(permission_code: str) -> Callable[..., AuthContext]:
    async def _checker(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
        if not has_permission(ctx.user.is_owner, ctx.permissions, permission_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied: requires '{permission_code}'",
            )
        return ctx

    return _checker


async def require_owner(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
    if not ctx.user.is_owner:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner-only access required",
        )
    return ctx
