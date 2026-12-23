"""Telegram webhook receiver with secret-token check and idempotent update persistence."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import constant_time_equals, hash_token
from app.db.session import get_db
from app.repositories.bot_repo import BotRepository
from app.services.update_service import UpdateIngestionService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post("/telegram/{bot_public_id}")
async def telegram_webhook(
    bot_public_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    bot = await BotRepository(db).get_by_public_id(bot_public_id)
    if bot is None or not bot.is_enabled:
        raise HTTPException(status_code=404, detail="Webhook endpoint not active")

    secret_header = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not secret_header or not constant_time_equals(
        bot.webhook_secret_hash, hash_token(secret_header)
    ):
        raise HTTPException(status_code=401, detail="Invalid webhook secret token")

    try:
        payload: dict[str, Any] = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON update payload") from exc

    if not isinstance(payload, dict) or "update_id" not in payload:
        raise HTTPException(status_code=400, detail="Missing update_id")

    ingestion = UpdateIngestionService(db)
    record, is_new = await ingestion.record_update_once(bot, payload)
    if not is_new or record is None:
        return {"ok": True, "duplicate": True}

    registry = getattr(request.app.state, "bot_registry", None)
    if registry is not None:
        try:
            await registry.feed_webhook_update(bot, payload)
            await ingestion.mark_processed(record)
        except Exception as exc:
            await ingestion.mark_failed(record, exc)
            logger.error("Failed processing update_id=%s bot_id=%s", payload.get("update_id"), bot.id)
            return {"ok": True, "duplicate": False, "status": "failed"}
    else:
        await ingestion.mark_processed(record)

    return {"ok": True, "duplicate": False, "status": "processed"}
