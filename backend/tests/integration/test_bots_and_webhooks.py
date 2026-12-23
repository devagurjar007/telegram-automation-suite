"""Integration tests for bot registration, token secrecy, webhook auth, and API failure resilience."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.bots import ConnectedBot

RAW_BOT_TOKEN = "7222333444:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_secret"
NEW_BOT_TOKEN = "7222333444:BBHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_rotat2"


@pytest.mark.asyncio
async def test_bot_token_never_exposed_and_webhook_deduplicates(app_client, test_cipher) -> None:
    client, verifier = app_client

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    csrf = login.json()["csrf_token"]

    # 1. Register working bot
    create = await client.post(
        "/api/v1/bots",
        json={
            "name": "UPSC Prep Bot",
            "role": "working",
            "bot_token": RAW_BOT_TOKEN,
            "mode": "webhook",
            "verify_with_telegram": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create.status_code == 201
    body_text = create.text
    assert RAW_BOT_TOKEN not in body_text
    assert "AAHdq" not in body_text
    bot_data = create.json()
    bot_id = bot_data["id"]
    webhook_path = bot_data["webhook_path"]

    # 2. Check activity logs and listing do not contain the raw token
    bots_list = await client.get("/api/v1/bots")
    assert RAW_BOT_TOKEN not in bots_list.text
    logs = await client.get("/api/v1/activity-logs")
    assert RAW_BOT_TOKEN not in logs.text

    # 3. Webhook rejects missing/invalid secret token
    update_payload = {
        "update_id": 5001,
        "message": {
            "message_id": 10,
            "from": {"id": 888777666, "is_bot": False, "first_name": "Priya"},
            "chat": {"id": 888777666, "type": "private"},
            "text": "/start batch_2027",
        },
    }
    bad_wh = await client.post(
        webhook_path, json=update_payload, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}
    )
    assert bad_wh.status_code == 401

    # Fetch real webhook secret directly from DB (encrypted) as Telegram server would hold it
    factory = get_session_factory()
    async with factory() as session:
        bot_row = (await session.execute(select(ConnectedBot).where(ConnectedBot.id == bot_id))).scalar_one()
        assert bot_row.token_encrypted != RAW_BOT_TOKEN
        real_wh_secret = test_cipher.decrypt(bot_row.webhook_secret_encrypted)

    wh1 = await client.post(
        webhook_path, json=update_payload, headers={"X-Telegram-Bot-Api-Secret-Token": real_wh_secret}
    )
    assert wh1.status_code == 200
    assert wh1.json()["duplicate"] is False

    wh2 = await client.post(
        webhook_path, json=update_payload, headers={"X-Telegram-Bot-Api-Secret-Token": real_wh_secret}
    )
    assert wh2.status_code == 200
    assert wh2.json()["duplicate"] is True

    # 4. Token rotation updates masked value and never leaks raw token
    rot = await client.post(
        f"/api/v1/bots/{bot_id}/rotate-token",
        json={"bot_token": NEW_BOT_TOKEN, "verify_with_telegram": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert rot.status_code == 200
    assert NEW_BOT_TOKEN not in rot.text
    assert rot.json()["token_masked"] != bot_data["token_masked"]

    # 5. Simulated Telegram API outage returns clean 502 without leaking token
    verifier.should_fail = True
    fail_verify = await client.post(
        f"/api/v1/bots/{bot_id}/verify",
        headers={"X-CSRF-Token": csrf},
    )
    assert fail_verify.status_code == 502
    assert NEW_BOT_TOKEN not in fail_verify.text
