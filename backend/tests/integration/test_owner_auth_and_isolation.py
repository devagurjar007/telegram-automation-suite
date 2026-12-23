"""Integration tests for owner-only auth, CSRF, staff RBAC boundaries, and magic links."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from app.config import Settings
from app.core.crypto import SecretCipher
from app.db.session import get_session_factory
from app.services.auth_service import AuthService


@pytest.mark.asyncio
async def test_unauthenticated_requests_denied(app_client) -> None:
    client, _ = app_client
    for path in ("/api/v1/overview", "/api/v1/bots", "/api/v1/users", "/api/v1/settings", "/api/v1/staff"):
        resp = await client.get(path)
        assert resp.status_code == 401


@pytest.mark.asyncio
async def test_owner_login_csrf_staff_isolation_and_magic_link(
    app_client,
    test_settings: Settings,
    test_cipher: SecretCipher,
) -> None:
    client: AsyncClient = app_client[0]

    # 1. Owner logs in
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    assert login.status_code == 200
    owner_csrf = login.json()["csrf_token"]
    assert login.json()["user"]["is_owner"] is True

    # 2. Missing CSRF token rejected on mutating endpoint
    no_csrf = await client.put(
        "/api/v1/settings",
        json={"owner_display_name": "Updated Owner"},
    )
    assert no_csrf.status_code == 403

    # 3. With CSRF token, owner updates settings & creates a Support Agent staff member
    ok_settings = await client.put(
        "/api/v1/settings",
        json={"owner_display_name": "Master Owner"},
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert ok_settings.status_code == 200
    assert ok_settings.json()["owner_display_name"] == "Master Owner"

    staff_resp = await client.post(
        "/api/v1/staff",
        json={
            "email": "agent@test.example.com",
            "display_name": "Support Agent 1",
            "password": "AgentStrongPass!2026",
            "role_slug": "support_agent",
        },
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert staff_resp.status_code == 201

    # 4. Cannot create a second primary owner
    dup_owner = await client.post(
        "/api/v1/staff",
        json={
            "email": "fakeowner@test.example.com",
            "display_name": "Fake Owner",
            "password": "AgentStrongPass!2026",
            "role_slug": "owner",
        },
        headers={"X-CSRF-Token": owner_csrf},
    )
    assert dup_owner.status_code == 400

    # 5. Logout owner and log in as Support Agent
    await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": owner_csrf})
    agent_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "agent@test.example.com", "password": "AgentStrongPass!2026"},
    )
    assert agent_login.status_code == 200
    agent_csrf = agent_login.json()["csrf_token"]
    assert agent_login.json()["user"]["is_owner"] is False

    # Support Agent can view overview and users, CANNOT access owner settings, staff, or bot registration
    assert (await client.get("/api/v1/overview")).status_code == 200
    assert (await client.get("/api/v1/users")).status_code == 200
    assert (await client.get("/api/v1/settings")).status_code == 403
    assert (await client.get("/api/v1/staff")).status_code == 403
    assert (
        await client.post(
            "/api/v1/bots",
            json={
                "name": "Hack Bot",
                "role": "working",
                "bot_token": "7123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_extra",
            },
            headers={"X-CSRF-Token": agent_csrf},
        )
    ).status_code == 403

    # 6. Control Bot single-use magic link strictly rejects non-owner Telegram IDs
    factory = get_session_factory()
    async with factory() as session:
        auth_svc = AuthService(session, test_settings, test_cipher)
        with pytest.raises(PermissionError):
            await auth_svc.issue_owner_magic_link_token(owner_telegram_id=12345)
        raw_magic = await auth_svc.issue_owner_magic_link_token(
            owner_telegram_id=test_settings.owner_telegram_id
        )

    # First use succeeds
    m1 = await client.post("/api/v1/auth/magic", json={"token": raw_magic})
    assert m1.status_code == 200
    assert m1.json()["user"]["is_owner"] is True

    # Replay fails
    m2 = await client.post("/api/v1/auth/magic", json={"token": raw_magic})
    assert m2.status_code == 401
