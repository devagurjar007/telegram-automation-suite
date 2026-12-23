"""Staff, roles, sessions, and magic-login repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import (
    MagicLoginToken,
    OwnerSettings,
    StaffRole,
    StaffSession,
    StaffUser,
)


class StaffRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_owner_settings(self) -> OwnerSettings | None:
        return await self.session.get(OwnerSettings, 1)

    async def get_role_by_slug(self, slug: str) -> StaffRole | None:
        stmt = select(StaffRole).where(StaffRole.slug == slug)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_roles(self) -> list[StaffRole]:
        stmt = select(StaffRole).order_by(StaffRole.id.asc())
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_user_by_email(self, email: str) -> StaffUser | None:
        stmt = select(StaffUser).where(
            StaffUser.email == email.lower().strip(),
            StaffUser.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_user_by_id(self, staff_id: int) -> StaffUser | None:
        stmt = select(StaffUser).where(
            StaffUser.id == staff_id,
            StaffUser.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_primary_owner(self) -> StaffUser | None:
        stmt = select(StaffUser).where(
            StaffUser.is_owner.is_(True),
            StaffUser.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_staff(self) -> list[StaffUser]:
        stmt = (
            select(StaffUser)
            .where(StaffUser.deleted_at.is_(None))
            .order_by(StaffUser.is_owner.desc(), StaffUser.id.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_session_by_hash(self, token_hash: str) -> StaffSession | None:
        stmt = select(StaffSession).where(StaffSession.session_token_hash == token_hash)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_magic_token_by_hash(self, token_hash: str) -> MagicLoginToken | None:
        stmt = select(MagicLoginToken).where(MagicLoginToken.token_hash == token_hash)
        return (await self.session.execute(stmt)).scalar_one_or_none()
