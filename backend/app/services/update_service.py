"""Idempotent Telegram update ingestion service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact_secrets
from app.db.base import utcnow
from app.models.bots import ConnectedBot, TelegramUpdate


def detect_update_type(payload: dict[str, Any]) -> tuple[str, int | None]:
    for key in (
        "message",
        "edited_message",
        "channel_post",
        "callback_query",
        "inline_query",
        "pre_checkout_query",
        "my_chat_member",
        "chat_member",
        "chat_join_request",
    ):
        if key in payload and isinstance(payload[key], dict):
            obj = payload[key]
            from_user = obj.get("from") or {}
            tg_user_id = from_user.get("id") if isinstance(from_user, dict) else None
            return key, int(tg_user_id) if tg_user_id is not None else None
    return "unknown", None


class UpdateIngestionService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def record_update_once(
        self,
        bot: ConnectedBot,
        payload: dict[str, Any],
    ) -> tuple[TelegramUpdate | None, bool]:
        """Persist an incoming update idempotently.

        Returns (record, is_new). If (bot_id, update_id) already exists, returns (None, False).
        """
        update_id = payload.get("update_id")
        if update_id is None:
            raise ValueError("Missing update_id in Telegram payload")

        bot_id = bot.id
        update_type, tg_user_id = detect_update_type(payload)
        record = TelegramUpdate(
            bot_id=bot_id,
            update_id=int(update_id),
            update_type=update_type,
            telegram_user_id=tg_user_id,
            status="received",
            payload=payload,
            received_at=utcnow(),
        )
        self.session.add(record)
        try:
            await self.session.flush()
            bot.last_update_at = utcnow()
            await self.session.commit()
            return record, True
        except IntegrityError:
            await self.session.rollback()
            return None, False

    async def mark_processed(self, record: TelegramUpdate) -> None:
        record.status = "processed"
        record.processed_at = utcnow()
        record.error_message = None
        await self.session.commit()

    async def mark_failed(self, record: TelegramUpdate, error: Exception | str) -> None:
        record.status = "failed"
        record.processed_at = utcnow()
        record.error_message = redact_secrets(str(error))[:2000]
        await self.session.commit()
