"""Tests for Working Bot handler logic: Devanagari user capture, admin guard, Stars-required commands."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.worker_handlers import handle_working_bot_message
from app.config import Settings
from app.core.crypto import SecretCipher
from app.repositories.staff_repo import StaffRepository
from app.repositories.user_repo import UserRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from app.services.user_service import UserService
from tests.conftest import FakeTelegramVerifier


def _fake_message(user_id: int, text: str, first_name: str = "अनन्या", username: str = "ananya"):
    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(
            id=user_id,
            first_name=first_name,
            last_name="शर्मा",
            username=username,
            language_code="hi",
            is_bot=False,
            is_premium=False,
        ),
    )


@pytest.mark.asyncio
async def test_working_bot_captures_devanagari_user_and_guards_admin(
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
            name="Hindi Exam Bot",
            role="working",
            bot_token="7333444555:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_extra",
            mode="polling",
        ),
        actor=owner,
    )

    # Regular student starts bot with referral param
    reply = await handle_working_bot_message(
        _fake_message(444555666, "/start ref_hindi_batch"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "अनन्या" in reply

    user = await UserRepository(db_session).get_by_bot_and_tg_id(bot.id, 444555666)
    assert user is not None
    assert user.first_name == "अनन्या"
    assert user.start_param == "ref_hindi_batch"

    # Unauthorized user blocked from /admin
    denied = await handle_working_bot_message(
        _fake_message(444555666, "/admin"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "not authorized" in denied.lower()

    # Owner allowed to run /admin
    allowed = await handle_working_bot_message(
        _fake_message(test_settings.owner_telegram_id, "/admin", first_name="Owner", username="owner"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "Owner Admin Summary" in allowed

    # Telegram Stars required commands
    paysup = await handle_working_bot_message(
        _fake_message(444555666, "/paysupport"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "XTR" in paysup or "Stars" in paysup

    terms = await handle_working_bot_message(
        _fake_message(444555666, "/terms"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "Terms" in terms

    # Banned user receives restricted notice
    await UserService(db_session).set_banned(user, banned=True, reason="Spam test", actor=owner)
    banned_reply = await handle_working_bot_message(
        _fake_message(444555666, "/help"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "restricted" in banned_reply.lower()
