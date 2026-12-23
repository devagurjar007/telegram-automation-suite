"""Shared pytest fixtures for Milestone 1 tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from cryptography.fernet import Fernet
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

# Ensure env vars exist before app.config / app.main are imported
os.environ.setdefault("APP_ENV", "testing")
os.environ.setdefault("OWNER_TELEGRAM_ID", "999000111")
os.environ.setdefault("OWNER_EMAIL", "owner@test.example.com")
os.environ.setdefault("OWNER_BOOTSTRAP_PASSWORD", "OwnerStrongPass!2026")
os.environ.setdefault("APP_SECRET_KEY", "test-secret-key-at-least-32-chars-long")
TEST_FERNET_KEY = Fernet.generate_key().decode("utf-8")
os.environ.setdefault("ENCRYPTION_KEY", TEST_FERNET_KEY)
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

from app.config import Settings, get_settings  # noqa: E402
from app.core.crypto import SecretCipher  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import dispose_db, get_engine, get_session_factory, init_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.auth_service import bootstrap_owner_and_roles  # noqa: E402


class FakeTelegramVerifier:
    """In-memory mock verifier so tests never hit live Telegram servers."""

    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.counter = 700000001
        self.webhooks_set: list[tuple[str, str]] = []
        self.webhooks_deleted: int = 0

    async def verify_token(self, token: str) -> tuple[int, str]:
        if self.should_fail:
            raise RuntimeError(f"Telegram API error for token {token}")
        bot_id = self.counter
        self.counter += 1
        return bot_id, f"test_bot_{bot_id}"

    async def set_webhook(self, token: str, url: str, secret_token: str) -> None:
        if self.should_fail:
            raise RuntimeError("Telegram unavailable")
        self.webhooks_set.append((url, secret_token))

    async def delete_webhook(self, token: str) -> None:
        self.webhooks_deleted += 1


@pytest.fixture
def test_settings(tmp_path) -> Settings:
    get_settings.cache_clear()
    db_file = tmp_path / "test_suite.db"
    return Settings(
        app_env="testing",
        owner_telegram_id=999000111,
        owner_display_name="Test Owner",
        owner_email="owner@test.example.com",
        owner_bootstrap_password="OwnerStrongPass!2026",
        app_secret_key="test-secret-key-at-least-32-chars-long",
        encryption_key=TEST_FERNET_KEY,
        database_url=f"sqlite+aiosqlite:///{db_file}",
        webhook_base_url="https://example.test",
        telegram_mode="webhook",
        cookie_secure=False,
    )


@pytest.fixture
def test_cipher(test_settings: Settings) -> SecretCipher:
    return SecretCipher(test_settings.encryption_keys_list)


@pytest_asyncio.fixture
async def db_session(test_settings: Settings) -> AsyncGenerator[AsyncSession, None]:
    init_db(test_settings.database_url)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as session:
        await bootstrap_owner_and_roles(session, test_settings)
        yield session

    await dispose_db()


@pytest_asyncio.fixture
async def app_client(test_settings: Settings) -> AsyncGenerator[tuple[AsyncClient, FakeTelegramVerifier], None]:
    init_db(test_settings.database_url)
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = get_session_factory()
    async with factory() as session:
        await bootstrap_owner_and_roles(session, test_settings)

    app = create_app(
        settings_override=test_settings,
        auto_bootstrap=False,
        connect_redis=False,
        start_polling_bots=False,
    )
    verifier = FakeTelegramVerifier()
    app.state.telegram_verifier = verifier

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, verifier

    await dispose_db()
