"""Bot registry service: encrypted token storage, safe verification, rotation, and webhook sync."""

from __future__ import annotations

import logging
from typing import Protocol

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import TelegramAPIError
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher, mask_bot_token, validate_telegram_token_format
from app.core.logging import redact_secrets
from app.core.security import generate_webhook_secret, hash_token
from app.db.base import utcnow
from app.models.bots import BotSettings, ConnectedBot
from app.models.system import StaffUser
from app.repositories.bot_repo import BotRepository
from app.schemas.bots import (
    BotCreateRequest,
    BotOut,
    BotSettingsOut,
    BotSettingsUpdate,
    BotUpdateRequest,
)
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)


class TelegramVerifier(Protocol):
    async def verify_token(self, token: str) -> tuple[int, str]: ...
    async def set_webhook(self, token: str, url: str, secret_token: str) -> None: ...
    async def delete_webhook(self, token: str) -> None: ...


class AiogramTelegramVerifier:
    """Real Telegram Bot API verifier with optional custom Local Bot API Server support."""

    def __init__(self, custom_api_url: str = "") -> None:
        self.custom_api_url = custom_api_url.strip()

    def _build_bot(self, token: str) -> Bot:
        if self.custom_api_url:
            server = TelegramAPIServer.from_base(self.custom_api_url)
            return Bot(token=token, session=AiohttpSession(api=server))
        return Bot(token=token)

    async def verify_token(self, token: str) -> tuple[int, str]:
        bot = self._build_bot(token)
        try:
            me = await bot.get_me()
            return int(me.id), str(me.username or "")
        finally:
            await bot.session.close()

    async def set_webhook(self, token: str, url: str, secret_token: str) -> None:
        bot = self._build_bot(token)
        try:
            await bot.set_webhook(url=url, secret_token=secret_token, drop_pending_updates=False)
        finally:
            await bot.session.close()

    async def delete_webhook(self, token: str) -> None:
        bot = self._build_bot(token)
        try:
            await bot.delete_webhook(drop_pending_updates=False)
        finally:
            await bot.session.close()


def serialize_bot(bot: ConnectedBot) -> BotOut:
    settings_out = None
    if bot.settings is not None:
        settings_out = BotSettingsOut(
            display_name=bot.settings.display_name,
            short_description=bot.settings.short_description,
            default_language=bot.settings.default_language,
            welcome_enabled=bot.settings.welcome_enabled,
            welcome_text=bot.settings.welcome_text,
            support_group_chat_id=bot.settings.support_group_chat_id,
            forum_topics_enabled=bot.settings.forum_topics_enabled,
            command_overrides=bot.settings.command_overrides or {},
            protect_content_default=bot.settings.protect_content_default,
        )
    return BotOut(
        id=bot.id,
        public_id=bot.public_id,
        name=bot.name,
        role=bot.role,
        telegram_bot_id=bot.telegram_bot_id,
        username=bot.username,
        token_masked=bot.token_masked,
        has_token=True,
        mode=bot.mode,
        status=bot.status,
        is_enabled=bot.is_enabled,
        webhook_path=f"/api/v1/webhooks/telegram/{bot.public_id}",
        last_verified_at=bot.last_verified_at,
        last_update_at=bot.last_update_at,
        last_error=redact_secrets(bot.last_error) if bot.last_error else None,
        settings=settings_out,
        created_at=bot.created_at,
    )


class BotService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        cipher: SecretCipher,
        verifier: TelegramVerifier | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.cipher = cipher
        self.repo = BotRepository(session)
        self.audit = AuditService(session)
        self.verifier: TelegramVerifier = verifier or AiogramTelegramVerifier(
            settings.telegram_bot_api_url
        )

    async def register_bot(
        self,
        data: BotCreateRequest,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> ConnectedBot:
        token = data.bot_token.strip()
        if not validate_telegram_token_format(token):
            raise HTTPException(status_code=400, detail="Invalid Telegram bot token format")

        tg_bot_id: int | None = None
        username: str | None = None
        status = "inactive"
        last_error: str | None = None
        last_verified_at = None

        if data.verify_with_telegram:
            try:
                tg_bot_id, username = await self.verifier.verify_token(token)
                status = "active"
                last_verified_at = utcnow()
            except (TelegramAPIError, Exception) as exc:
                raise HTTPException(
                    status_code=502,
                    detail=f"Telegram verification failed: {redact_secrets(str(exc))}",
                ) from exc

        if tg_bot_id is not None:
            existing = await self.repo.get_by_telegram_bot_id(tg_bot_id)
            if existing is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"This Telegram bot (@{existing.username or tg_bot_id}) is already registered",
                )

        webhook_secret = generate_webhook_secret()
        bot = ConnectedBot(
            name=data.name.strip(),
            role=data.role,
            telegram_bot_id=tg_bot_id,
            username=username,
            token_encrypted=self.cipher.encrypt(token),
            token_masked=mask_bot_token(token),
            webhook_secret_encrypted=self.cipher.encrypt(webhook_secret),
            webhook_secret_hash=hash_token(webhook_secret),
            mode=data.mode,
            status=status,
            is_enabled=True,
            last_verified_at=last_verified_at,
            last_error=last_error,
        )
        bot_settings = BotSettings(
            display_name=data.name.strip(),
            default_language=self.settings.default_language,
        )
        await self.repo.create(bot, bot_settings)
        await self.audit.log(
            action="bot.registered",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"name": bot.name, "role": bot.role, "username": username, "mode": bot.mode},
            ip_address=ip_address,
        )
        await self.session.commit()
        return bot

    async def verify_bot(self, bot: ConnectedBot, actor: StaffUser, ip_address: str | None = None) -> ConnectedBot:
        token = self.cipher.decrypt(bot.token_encrypted)
        try:
            tg_bot_id, username = await self.verifier.verify_token(token)
            bot.telegram_bot_id = tg_bot_id
            bot.username = username
            bot.status = "active"
            bot.last_verified_at = utcnow()
            bot.last_error = None
        except Exception as exc:
            bot.status = "error"
            bot.last_error = redact_secrets(str(exc))
            await self.session.commit()
            raise HTTPException(
                status_code=502,
                detail=f"Unable to reach Telegram API for this bot: {bot.last_error}",
            ) from exc

        await self.audit.log(
            action="bot.verified",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"username": bot.username, "status": bot.status},
            ip_address=ip_address,
        )
        await self.session.commit()
        return bot

    async def rotate_token(
        self,
        bot: ConnectedBot,
        new_token: str,
        *,
        verify_with_telegram: bool,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> ConnectedBot:
        token = new_token.strip()
        if not validate_telegram_token_format(token):
            raise HTTPException(status_code=400, detail="Invalid Telegram bot token format")

        if verify_with_telegram:
            try:
                tg_bot_id, username = await self.verifier.verify_token(token)
                bot.telegram_bot_id = tg_bot_id
                bot.username = username
                bot.last_verified_at = utcnow()
                bot.status = "active"
                bot.last_error = None
            except Exception as exc:
                raise HTTPException(
                    status_code=502,
                    detail=f"New token failed Telegram verification: {redact_secrets(str(exc))}",
                ) from exc

        new_wh_secret = generate_webhook_secret()
        bot.token_encrypted = self.cipher.encrypt(token)
        bot.token_masked = mask_bot_token(token)
        bot.webhook_secret_encrypted = self.cipher.encrypt(new_wh_secret)
        bot.webhook_secret_hash = hash_token(new_wh_secret)

        await self.audit.log(
            action="bot.token_rotated",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"username": bot.username, "token_masked": bot.token_masked},
            ip_address=ip_address,
        )
        await self.session.commit()
        return bot

    async def update_bot(
        self,
        bot: ConnectedBot,
        data: BotUpdateRequest,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> ConnectedBot:
        changed: dict[str, object] = {}
        if data.name is not None:
            bot.name = data.name.strip()
            changed["name"] = bot.name
        if data.mode is not None:
            bot.mode = data.mode
            changed["mode"] = bot.mode
        if data.is_enabled is not None:
            bot.is_enabled = data.is_enabled
            changed["is_enabled"] = bot.is_enabled
        await self.audit.log(
            action="bot.updated",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details=changed,
            ip_address=ip_address,
        )
        await self.session.commit()
        return bot

    async def update_settings(
        self,
        bot: ConnectedBot,
        data: BotSettingsUpdate,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> ConnectedBot:
        if bot.settings is None:
            bot.settings = BotSettings(bot_id=bot.id)
        for field_name in (
            "display_name",
            "short_description",
            "default_language",
            "welcome_enabled",
            "welcome_text",
            "support_group_chat_id",
            "forum_topics_enabled",
            "command_overrides",
            "protect_content_default",
        ):
            value = getattr(data, field_name)
            if value is not None:
                setattr(bot.settings, field_name, value)

        await self.audit.log(
            action="bot.settings_updated",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"fields": [k for k, v in data.model_dump(exclude_none=True).items()]},
            ip_address=ip_address,
        )
        await self.session.commit()
        return bot

    async def sync_webhook(
        self,
        bot: ConnectedBot,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> dict[str, object]:
        token = self.cipher.decrypt(bot.token_encrypted)
        if bot.mode == "webhook":
            base = self.settings.webhook_base_url.rstrip("/")
            if not base.startswith("https://"):
                raise HTTPException(
                    status_code=400,
                    detail="WEBHOOK_BASE_URL must be configured with https:// before syncing webhook",
                )
            url = f"{base}/api/v1/webhooks/telegram/{bot.public_id}"
            secret = self.cipher.decrypt(bot.webhook_secret_encrypted)
            try:
                await self.verifier.set_webhook(token, url, secret)
                bot.status = "active"
                bot.last_error = None
            except Exception as exc:
                bot.status = "error"
                bot.last_error = redact_secrets(str(exc))
                await self.session.commit()
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to register webhook with Telegram: {bot.last_error}",
                ) from exc
            result = {"mode": "webhook", "webhook_url": url}
        else:
            try:
                await self.verifier.delete_webhook(token)
            except Exception as exc:
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to delete webhook: {redact_secrets(str(exc))}",
                ) from exc
            result = {"mode": "polling", "webhook_url": None}

        await self.audit.log(
            action="bot.webhook_synced",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"mode": bot.mode},
            ip_address=ip_address,
        )
        await self.session.commit()
        return result

    async def soft_delete_bot(
        self,
        bot: ConnectedBot,
        *,
        actor: StaffUser,
        ip_address: str | None = None,
    ) -> None:
        bot.deleted_at = utcnow()
        bot.is_enabled = False
        bot.status = "inactive"
        await self.audit.log(
            action="bot.deleted",
            target_type="connected_bot",
            target_id=str(bot.id),
            actor=actor,
            details={"name": bot.name, "username": bot.username},
            ip_address=ip_address,
        )
        await self.session.commit()
