"""End-to-end smoke test covering health checks, security headers, diagnostics, and user tags."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_m1_health_headers_diagnostics_and_tags(app_client) -> None:
    client, _ = app_client

    live = await client.get("/api/v1/health")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert live.headers["x-content-type-options"] == "nosniff"
    assert live.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in live.headers

    ready = await client.get("/api/v1/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    csrf = login.json()["csrf_token"]

    diag = await client.get("/api/v1/diagnostics")
    assert diag.status_code == 200
    assert diag.json()["database"] == "ok"
    assert diag.json()["config"]["owner_telegram_id"] == 999000111
    assert "encryption_key" not in diag.text.lower()

    # Tag creation
    tag = await client.post(
        "/api/v1/users/tags",
        json={"name": "UPSC Batch 1", "color": "#0ea5e9", "description": "Morning batch"},
        headers={"X-CSRF-Token": csrf},
    )
    assert tag.status_code == 201
    assert tag.json()["slug"] == "upsc-batch-1"
