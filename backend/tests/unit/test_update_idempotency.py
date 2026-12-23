"""Integration tests for idempotent Telegram update ingestion."""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher
from app.models.bots import TelegramUpdate
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from app.services.update_service import UpdateIngestionService
from tests.conftest import FakeTelegramVerifier


@pytest.mark.asyncio
async def test_duplicate_update_id_is_rejected_idempotently(
    db_session: AsyncSession,
    test_settings: Settings,
    test_cipher: SecretCipher,
) -> None:
    owner = await StaffRepository(db_session).get_primary_owner()
    assert owner is not None

    bot = await BotService(
        db_session, test_settings, test_cipher, verifier=FakeTelegramVerifier()
    ).register_bot(
        BotCreateRequest(
            name="Study Bot",
            role="working",
            bot_token="7123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_extra",
            mode="webhook",
        ),
        actor=owner,
    )

    payload = {
        "update_id": 100042,
        "message": {
            "message_id": 7,
            "from": {"id": 555666777, "is_bot": False, "first_name": "आरव"},
            "chat": {"id": 555666777, "type": "private"},
            "text": "/start ref_youtube",
        },
    }

    bot_id = bot.id
    svc = UpdateIngestionService(db_session)
    rec1, is_new1 = await svc.record_update_once(bot, payload)
    assert is_new1 is True
    assert rec1 is not None
    await svc.mark_processed(rec1)

    rec2, is_new2 = await svc.record_update_once(bot, payload)
    assert is_new2 is False
    assert rec2 is None

    count = (
        await db_session.execute(
            select(func.count(TelegramUpdate.id)).where(
                TelegramUpdate.bot_id == bot_id,
                TelegramUpdate.update_id == 100042,
            )
        )
    ).scalar_one()
    assert count == 1
