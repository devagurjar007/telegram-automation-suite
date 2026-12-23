"""Bot registry repository."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bots import BotSettings, ConnectedBot


class BotRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def list_active(self) -> list[ConnectedBot]:
        stmt = (
            select(ConnectedBot)
            .where(ConnectedBot.deleted_at.is_(None))
            .order_by(ConnectedBot.role.asc(), ConnectedBot.id.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_by_id(self, bot_id: int) -> ConnectedBot | None:
        stmt = select(ConnectedBot).where(
            ConnectedBot.id == bot_id, ConnectedBot.deleted_at.is_(None)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_public_id(self, public_id: str) -> ConnectedBot | None:
        stmt = select(ConnectedBot).where(
            ConnectedBot.public_id == public_id, ConnectedBot.deleted_at.is_(None)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_telegram_bot_id(self, telegram_bot_id: int) -> ConnectedBot | None:
        stmt = select(ConnectedBot).where(
            ConnectedBot.telegram_bot_id == telegram_bot_id,
            ConnectedBot.deleted_at.is_(None),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(self, bot: ConnectedBot, settings: BotSettings) -> ConnectedBot:
        bot.settings = settings
        self.session.add(bot)
        await self.session.flush()
        return bot
