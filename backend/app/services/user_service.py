"""User management service: capture/upsert, tags, profile updates, ban/unban, anonymization."""

from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.system import StaffUser
from app.models.users import (
    TelegramUser,
    UserPreferences,
    UserProfile,
    UserTag,
    UserTagAssignment,
)
from app.repositories.user_repo import UserRepository
from app.schemas.users import TagOut, TelegramUserOut, UserProfileOut, UserUpdateRequest
from app.services.audit_service import AuditService


def slugify_tag(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9\u0900-\u097F]+", "-", name.strip().lower()).strip("-")
    return cleaned[:64] or "tag"


def serialize_user(user: TelegramUser) -> TelegramUserOut:
    profile = None
    if user.profile is not None:
        profile = UserProfileOut(
            email=user.profile.email,
            phone=user.profile.phone,
            exam_target=user.profile.exam_target,
            batch_label=user.profile.batch_label,
            internal_notes=user.profile.internal_notes,
        )
    tags = [
        TagOut(
            id=assign.tag.id,
            slug=assign.tag.slug,
            name=assign.tag.name,
            color=assign.tag.color,
            description=assign.tag.description,
        )
        for assign in (user.tag_assignments or [])
        if assign.tag is not None
    ]
    return TelegramUserOut(
        id=user.id,
        bot_id=user.bot_id,
        telegram_user_id=user.telegram_user_id,
        username=user.username,
        first_name=user.first_name,
        last_name=user.last_name,
        language_code=user.language_code,
        is_premium=user.is_premium,
        is_blocked=user.is_blocked,
        is_banned=user.is_banned,
        ban_reason=user.ban_reason,
        start_param=user.start_param,
        message_count=user.message_count,
        first_seen_at=user.first_seen_at,
        last_seen_at=user.last_seen_at,
        tags=tags,
        profile=profile,
    )


class UserService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = UserRepository(session)
        self.audit = AuditService(session)

    async def upsert_from_telegram(
        self,
        *,
        bot_id: int,
        telegram_user_id: int,
        username: str | None = None,
        first_name: str = "",
        last_name: str = "",
        language_code: str | None = None,
        is_premium: bool = False,
        is_bot_account: bool = False,
        start_param: str | None = None,
        increment_messages: bool = True,
    ) -> tuple[TelegramUser, bool]:
        """Insert or update a Telegram user record. Returns (user, is_new)."""
        user = await self.repo.get_by_bot_and_tg_id(bot_id, telegram_user_id)
        now = utcnow()
        if user is None:
            user = TelegramUser(
                bot_id=bot_id,
                telegram_user_id=telegram_user_id,
                username=username,
                first_name=first_name or "",
                last_name=last_name or "",
                language_code=language_code,
                is_premium=is_premium,
                is_bot_account=is_bot_account,
                start_param=start_param[:128] if start_param else None,
                message_count=1 if increment_messages else 0,
                first_seen_at=now,
                last_seen_at=now,
            )
            user.profile = UserProfile()
            user.preferences = UserPreferences(
                preferred_language="hi" if (language_code or "").startswith("hi") else "en"
            )
            self.session.add(user)
            await self.session.commit()
            return user, True

        user.username = username
        user.first_name = first_name or user.first_name
        user.last_name = last_name or ""
        user.language_code = language_code or user.language_code
        user.is_premium = is_premium
        user.is_blocked = False
        user.last_seen_at = now
        if start_param and not user.start_param:
            user.start_param = start_param[:128]
        if increment_messages:
            user.message_count += 1
        await self.session.commit()
        return user, False

    async def set_banned(
        self,
        user: TelegramUser,
        *,
        banned: bool,
        reason: str,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> TelegramUser:
        user.is_banned = banned
        user.ban_reason = reason.strip() if banned else None
        await self.audit.log(
            action="user.banned" if banned else "user.unbanned",
            target_type="telegram_user",
            target_id=str(user.id),
            actor=actor,
            details={"telegram_user_id": user.telegram_user_id, "reason": user.ban_reason},
            ip_address=ip_address,
        )
        await self.session.commit()
        return user

    async def update_profile(
        self,
        user: TelegramUser,
        data: UserUpdateRequest,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> TelegramUser:
        if user.profile is None:
            user.profile = UserProfile(user_id=user.id)
        for field in ("email", "phone", "exam_target", "batch_label", "internal_notes"):
            value = getattr(data, field)
            if value is not None:
                setattr(user.profile, field, value)
        await self.audit.log(
            action="user.profile_updated",
            target_type="telegram_user",
            target_id=str(user.id),
            actor=actor,
            details={"fields": list(data.model_dump(exclude_none=True).keys())},
            ip_address=ip_address,
        )
        await self.session.commit()
        return user

    async def create_tag(
        self,
        *,
        name: str,
        color: str,
        description: str,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> UserTag:
        slug = slugify_tag(name)
        existing = await self.repo.get_tag_by_slug(slug)
        if existing is not None:
            raise HTTPException(status_code=409, detail=f"Tag '{slug}' already exists")
        tag = UserTag(slug=slug, name=name.strip(), color=color, description=description.strip())
        self.session.add(tag)
        await self.audit.log(
            action="tag.created",
            target_type="user_tag",
            target_id=slug,
            actor=actor,
            details={"name": tag.name, "color": tag.color},
            ip_address=ip_address,
        )
        await self.session.commit()
        return tag

    async def assign_tag(
        self,
        user: TelegramUser,
        tag_id: int,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> TelegramUser:
        tag = await self.session.get(UserTag, tag_id)
        if tag is None:
            raise HTTPException(status_code=404, detail="Tag not found")
        existing = (
            await self.session.execute(
                select(UserTagAssignment).where(
                    UserTagAssignment.user_id == user.id,
                    UserTagAssignment.tag_id == tag_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.session.add(UserTagAssignment(user_id=user.id, tag_id=tag_id))
            await self.audit.log(
                action="user.tag_assigned",
                target_type="telegram_user",
                target_id=str(user.id),
                actor=actor,
                details={"tag_slug": tag.slug},
                ip_address=ip_address,
            )
            await self.session.commit()
            await self.session.refresh(user)
        return user

    async def remove_tag(
        self,
        user: TelegramUser,
        tag_id: int,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> TelegramUser:
        await self.session.execute(
            delete(UserTagAssignment).where(
                UserTagAssignment.user_id == user.id,
                UserTagAssignment.tag_id == tag_id,
            )
        )
        await self.audit.log(
            action="user.tag_removed",
            target_type="telegram_user",
            target_id=str(user.id),
            actor=actor,
            details={"tag_id": tag_id},
            ip_address=ip_address,
        )
        await self.session.commit()
        await self.session.refresh(user)
        return user
