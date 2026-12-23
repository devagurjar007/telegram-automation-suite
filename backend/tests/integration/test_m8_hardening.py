"""Milestone 8 hardening tests: Mandatory Test #22 (Telegram API downtime & retries), M7 owner-only RBAC isolation, and secret-free exports."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher
from app.models.comm_mod import Broadcast, BroadcastRecipient
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from app.services.comm_mod_service import BroadcastService
from app.services.user_service import UserService
from tests.conftest import FakeTelegramVerifier


class DownTelegramVerifier:
    """Simulates Telegram API network outage."""

    async def verify_token(self, token: str):
        raise TimeoutError(f"Telegram API unreachable while calling with {token}")


class FlakyBroadcastSender:
    """Fails transiently on first attempt for user 2002, succeeds on retry."""

    def __init__(self) -> None:
        self.fail_once = True
        self.sent: list[int] = []

    async def send(self, bot_id: int, telegram_user_id: int, text: str) -> str:
        if telegram_user_id == 2002 and self.fail_once:
            self.fail_once = False
            raise ConnectionError("Temporary Telegram API 502 Bad Gateway")
        self.sent.append(telegram_user_id)
        return "sent"


@pytest.mark.asyncio
async def test_m8_telegram_api_downtime_and_temporary_error_recovery(
    db_session: AsyncSession,
    test_settings: Settings,
    test_cipher: SecretCipher,
) -> None:
    """Mandatory Test #22: handles Telegram API downtime and temporary errors cleanly without leaking tokens."""
    owner = await StaffRepository(db_session).get_primary_owner()
    assert owner is not None

    secret_token = "7999888777:AAH_DOWNTIME_SECRET_TOKEN_012345678"

    # 1. Bot registration during Telegram API outage fails safely (502) and NEVER leaks token
    down_svc = BotService(db_session, test_settings, test_cipher, verifier=DownTelegramVerifier())
    with pytest.raises(Exception) as exc_info:
        await down_svc.register_bot(
            BotCreateRequest(
                name="Outage Bot",
                role="working",
                bot_token=secret_token,
                mode="polling",
            ),
            actor=owner,
        )
    assert getattr(exc_info.value, "status_code", None) == 502
    assert secret_token not in str(exc_info.value)

    # 2. Register normally, then simulate transient 502 during broadcast & verify clean retry
    bot = await BotService(
        db_session, test_settings, test_cipher, verifier=FakeTelegramVerifier()
    ).register_bot(
        BotCreateRequest(
            name="Resilience Bot",
            role="working",
            bot_token="7999888776:AAH_OK_TOKEN_FOR_RETRY_0123456789ab",
            mode="polling",
        ),
        actor=owner,
    )
    us = UserService(db_session)
    for uid in (2001, 2002):
        await us.upsert_from_telegram(bot_id=bot.id, telegram_user_id=uid, first_name=f"Student {uid}")

    bc = Broadcast(bot_id=bot.id, title="Resilience Notice", message_text="Class live at 8 PM IST")
    db_session.add(bc)
    await db_session.commit()

    sender = FlakyBroadcastSender()
    bc_svc = BroadcastService(db_session, sender=sender)
    await bc_svc.snapshot_recipients(bc)
    first_pass = await bc_svc.run_broadcast(bc)
    assert first_pass.status == "completed"
    assert first_pass.sent_count == 1
    assert first_pass.failed_count == 1

    # Reset failed recipient back to pending (retry flow) and re-run after Telegram recovers
    failed_rows = (
        await db_session.execute(
            select(BroadcastRecipient).where(
                BroadcastRecipient.broadcast_id == bc.id,
                BroadcastRecipient.status == "failed",
            )
        )
    ).scalars().all()
    assert len(failed_rows) == 1
    for row in failed_rows:
        row.status = "pending"
    bc.failed_count = 0
    bc.status = "draft"
    await db_session.commit()

    second_pass = await bc_svc.run_broadcast(bc)
    assert second_pass.status == "completed"
    assert second_pass.sent_count == 2
    assert second_pass.failed_count == 0
    assert sorted(sender.sent) == [2001, 2002]


@pytest.mark.asyncio
async def test_m8_staff_isolation_on_m7_owner_only_and_exports_clean(
    app_client: tuple[AsyncClient, FakeTelegramVerifier],
) -> None:
    """Verify Support Agent cannot access M7 owner-only endpoints (/backups, /ai/status) and exports leak no secrets."""
    client, _ = app_client

    # Owner login & create support_agent
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    assert login.status_code == 200
    owner_csrf = login.json()["csrf_token"]

    staff = await client.post(
        "/api/v1/staff",
        json={
            "email": "m8agent@test.example.com",
            "display_name": "M8 Support Agent",
            "password": "AgentStrongPass!2026",
            "role_slug": "support_agent",
        },
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert staff.status_code == 201

    # Owner creates a backup and verifies download JSON contains zero secrets
    bk = await client.post(
        "/api/v1/backups",
        json={"notes": "M8 hardening check"},
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert bk.status_code == 201
    bk_id = bk.json()["id"]
    dl = await client.get(f"/api/v1/backups/{bk_id}/download")
    assert dl.status_code == 200
    assert "token_encrypted" not in dl.text
    assert "password_hash" not in dl.text
    assert "webhook_secret" not in dl.text
    assert "OwnerStrongPass" not in dl.text

    # Logout owner and login as support_agent
    await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": owner_csrf})
    agent_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "m8agent@test.example.com", "password": "AgentStrongPass!2026"},
    )
    assert agent_login.status_code == 200
    agent_csrf = agent_login.json()["csrf_token"]

    # Every owner-only route must strictly return 403
    for path in ("/api/v1/backups", "/api/v1/ai/status", "/api/v1/settings", "/api/v1/staff"):
        assert (await client.get(path)).status_code == 403
    assert (
        await client.post(
            "/api/v1/backups",
            json={"notes": "forbidden"},
            headers={"X-CSRF-Token": agent_csrf},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/ai/test",
            json={"task_type": "refund", "prompt": "refund"},
            headers={"X-CSRF-Token": agent_csrf},
        )
    ).status_code == 403
