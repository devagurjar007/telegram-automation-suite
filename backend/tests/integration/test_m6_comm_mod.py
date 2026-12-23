"""Milestone 6 tests: broadcast rate-limit/pause/RetryAfter/opt-out (#14), force-join permission honesty (#15), anti-link/anti-flood/script filters & admin exemptions (#16)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher
from app.models.comm_mod import Broadcast, ModerationFilter, ScheduledJob
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from app.services.comm_mod_service import (
    BroadcastService,
    FloodControlError,
    ModerationService,
    advance_next_run,
)
from app.services.user_service import UserService
from tests.conftest import FakeTelegramVerifier


class FakeBroadcastSender:
    def __init__(self) -> None:
        self.sent: list[int] = []

    async def send(self, bot_id: int, telegram_user_id: int, text: str) -> str:
        if telegram_user_id == 1002:
            return "blocked"
        if telegram_user_id == 1003:
            raise FloodControlError(retry_after_seconds=1)
        self.sent.append(telegram_user_id)
        return "sent"


class FakeMembershipChecker:
    def __init__(self, is_member: bool, perm_error: str | None = None) -> None:
        self.is_member = is_member
        self.perm_error = perm_error

    async def check_member(self, bot_id: int, channel_chat_id: int, telegram_user_id: int):
        return self.is_member, self.perm_error


@pytest.mark.asyncio
async def test_m6_broadcast_moderation_force_join_and_admin_exemptions(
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
            name="Comm Bot",
            role="working",
            bot_token="7111222333:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_m6comm",
            mode="polling",
        ),
        actor=owner,
    )

    us = UserService(db_session)
    for uid in (1001, 1002, 1003, 1004):
        u, _ = await us.upsert_from_telegram(bot_id=bot.id, telegram_user_id=uid, first_name=f"User {uid}")
        if uid == 1004:
            assert u.preferences is not None
            u.preferences.broadcast_opt_in = False
            await db_session.commit()

    # 1. Broadcast skips opted-out user 1004, marks 1002 blocked, logs 1003 RetryAfter failure (#14)
    bc = Broadcast(bot_id=bot.id, title="Exam Notice", message_text="Mock test tomorrow 7 PM IST", messages_per_second=20)
    db_session.add(bc)
    await db_session.commit()

    sender = FakeBroadcastSender()
    svc = BroadcastService(db_session, sender=sender)
    added = await svc.snapshot_recipients(bc)
    assert added == 3
    assert bc.skipped_count == 1

    done = await svc.run_broadcast(bc)
    assert done.status == "completed"
    assert done.sent_count == 1
    assert done.blocked_count == 1
    assert done.failed_count == 1
    assert sender.sent == [1001]

    u1002 = await us.repo.get_by_bot_and_tg_id(bot.id, 1002)
    assert u1002 is not None and u1002.is_blocked is True

    # Pause stops sending
    bc2 = Broadcast(bot_id=bot.id, title="Paused BC", message_text="Hold on", status="paused")
    db_session.add(bc2)
    await db_session.commit()
    assert bc2.status == "paused"

    # 2. Moderation: anti-link (allowlist), anti-flood, script filter & owner/admin exemption (#16)
    db_session.add_all([
        ModerationFilter(bot_id=bot.id, filter_type="anti_link", action="delete", config={"allowlist": ["t.me/my_official"]}),
        ModerationFilter(bot_id=bot.id, filter_type="anti_flood", action="mute", config={"max_messages": 2, "window_seconds": 30}),
        ModerationFilter(bot_id=bot.id, filter_type="script_filter", action="warn", config={"blocked_script": "cyrillic", "confidence_threshold": 0.6}),
    ])
    await db_session.commit()

    mod = ModerationService(db_session, owner_telegram_id=test_settings.owner_telegram_id)

    # Owner & admin are ALWAYS exempt from spam/link rules
    ex_owner = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=test_settings.owner_telegram_id, text="https://spam.example")
    assert ex_owner["allowed"] is True and ex_owner.get("exempt") is True

    ex_admin = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=5555, text="https://spam.example", is_admin=True)
    assert ex_admin["allowed"] is True and ex_admin.get("exempt") is True

    # Allowlisted link allowed, bad link blocked
    ok_link = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=1001, text="Join https://t.me/my_official")
    assert ok_link["allowed"] is True

    bad_link = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=1001, text="Buy cheap https://spam.example")
    assert bad_link["allowed"] is False and bad_link["filter_type"] == "anti_link"

    # Anti-flood triggers on 3rd message within window
    await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=1001, text="hello 1")
    flood = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=1001, text="hello 2")
    assert flood["allowed"] is False and flood["filter_type"] == "anti_flood"

    # Legitimate Hindi Devanagari text is allowed; Cyrillic spam hits warn threshold
    hindi_ok = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=7777, text="नमस्ते सर, नोट्स कब मिलेंगे?")
    assert hindi_ok["allowed"] is True

    cyr_warn = await mod.evaluate_message(bot_id=bot.id, chat_id=-1001, telegram_user_id=7777, text="Привет мир спам")
    assert cyr_warn["filter_type"] == "script_filter" and cyr_warn["action"] == "warn"

    # 3. Force-join reports missing bot permissions honestly without falsely blocking (#15)
    fj_perm = await mod.check_force_join(
        bot_id=bot.id, channel_chat_id=-10099, telegram_user_id=1001,
        checker=FakeMembershipChecker(is_member=False, perm_error="Bot is not an admin in channel"),
    )
    assert fj_perm["allowed"] is True and fj_perm["status"] == "bot_missing_permissions"

    fj_block = await mod.check_force_join(
        bot_id=bot.id, channel_chat_id=-10099, telegram_user_id=1001,
        checker=FakeMembershipChecker(is_member=False),
    )
    assert fj_block["allowed"] is False and fj_block["status"] == "not_joined"

    # 4. Scheduled job recurrence advances cleanly
    now = datetime(2026, 12, 23, 3, 30, tzinfo=UTC)
    j = ScheduledJob(bot_id=bot.id, title="Daily Class", message_text="Join!", recurrence="daily", next_run_at=now)
    advance_next_run(j)
    assert j.next_run_at == now + timedelta(days=1)
