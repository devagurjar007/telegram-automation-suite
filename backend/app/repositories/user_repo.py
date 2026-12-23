"""Telegram end-user / student repository."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.users import TelegramUser, UserTag, UserTagAssignment


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_pk: int) -> TelegramUser | None:
        stmt = select(TelegramUser).where(
            TelegramUser.id == user_pk,
            TelegramUser.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_bot_and_tg_id(self, bot_id: int, tg_user_id: int) -> TelegramUser | None:
        stmt = select(TelegramUser).where(
            TelegramUser.bot_id == bot_id,
            TelegramUser.telegram_user_id == tg_user_id,
            TelegramUser.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_users(
        self,
        *,
        bot_id: int | None = None,
        search: str | None = None,
        is_banned: bool | None = None,
        is_blocked: bool | None = None,
        tag_slug: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[TelegramUser], int]:
        stmt = select(TelegramUser).where(TelegramUser.deleted_at.is_(None))
        count_stmt = select(func.count(func.distinct(TelegramUser.id))).where(
            TelegramUser.deleted_at.is_(None)
        )

        if bot_id is not None:
            stmt = stmt.where(TelegramUser.bot_id == bot_id)
            count_stmt = count_stmt.where(TelegramUser.bot_id == bot_id)
        if is_banned is not None:
            stmt = stmt.where(TelegramUser.is_banned == is_banned)
            count_stmt = count_stmt.where(TelegramUser.is_banned == is_banned)
        if is_blocked is not None:
            stmt = stmt.where(TelegramUser.is_blocked == is_blocked)
            count_stmt = count_stmt.where(TelegramUser.is_blocked == is_blocked)
        if search:
            q = search.strip()
            filters = [
                TelegramUser.username.ilike(f"%{q}%"),
                TelegramUser.first_name.ilike(f"%{q}%"),
                TelegramUser.last_name.ilike(f"%{q}%"),
            ]
            if q.isdigit():
                filters.append(TelegramUser.telegram_user_id == int(q))
            cond = or_(*filters)
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)
        if tag_slug:
            stmt = (
                stmt.join(UserTagAssignment, UserTagAssignment.user_id == TelegramUser.id)
                .join(UserTag, UserTag.id == UserTagAssignment.tag_id)
                .where(UserTag.slug == tag_slug)
            )
            count_stmt = (
                count_stmt.join(UserTagAssignment, UserTagAssignment.user_id == TelegramUser.id)
                .join(UserTag, UserTag.id == UserTagAssignment.tag_id)
                .where(UserTag.slug == tag_slug)
            )

        total = int((await self.session.execute(count_stmt)).scalar_one())
        rows = (
            await self.session.execute(
                stmt.order_by(TelegramUser.last_seen_at.desc(), TelegramUser.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        return list(rows), total

    async def list_tags(self) -> list[UserTag]:
        return list(
            (await self.session.execute(select(UserTag).order_by(UserTag.name.asc()))).scalars().all()
        )

    async def get_tag_by_slug(self, slug: str) -> UserTag | None:
        stmt = select(UserTag).where(UserTag.slug == slug)
        return (await self.session.execute(stmt)).scalar_one_or_none()
