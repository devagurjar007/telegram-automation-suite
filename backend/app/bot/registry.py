"""Multi-bot runtime registry managing aiogram 3 Bots, Dispatchers, and webhook update feeding."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import Update

from app.bot.control_handlers import build_control_router
from app.bot.worker_handlers import build_working_router
from app.config import Settings
from app.core.crypto import SecretCipher
from app.core.logging import redact_secrets
from app.db.session import get_session_factory
from app.models.bots import ConnectedBot

logger = logging.getLogger(__name__)


class MultiBotRegistry:
    def __init__(self, settings: Settings, cipher: SecretCipher) -> None:
        self.settings = settings
        self.cipher = cipher
        self._bots: dict[int, Bot] = {}
        self._dispatchers: dict[int, Dispatcher] = {}
        self._polling_tasks: dict[int, asyncio.Task[None]] = {}

    def _create_bot(self, token: str) -> Bot:
        defaults = DefaultBotProperties(parse_mode=ParseMode.HTML)
        api_url = self.settings.telegram_bot_api_url.strip()
        if api_url:
            server = TelegramAPIServer.from_base(api_url)
            return Bot(token=token, session=AiohttpSession(api=server), default=defaults)
        return Bot(token=token, default=defaults)

    def _ensure_runtime(self, bot_record: ConnectedBot) -> tuple[Bot, Dispatcher]:
        if bot_record.id in self._bots and bot_record.id in self._dispatchers:
            return self._bots[bot_record.id], self._dispatchers[bot_record.id]

        token = self.cipher.decrypt(bot_record.token_encrypted)
        bot = self._create_bot(token)
        dp = Dispatcher()
        if bot_record.role == "control":
            dp.include_router(build_control_router(self.settings, self.cipher))
        else:
            dp.include_router(build_working_router(self.settings, bot_record, get_session_factory()))
        self._bots[bot_record.id] = bot
        self._dispatchers[bot_record.id] = dp
        return bot, dp

    async def feed_webhook_update(self, bot_record: ConnectedBot, raw_update: dict[str, Any]) -> None:
        """Process a raw Telegram update through aiogram Dispatcher with safe error handling."""
        bot, dp = self._ensure_runtime(bot_record)
        update = Update.model_validate(raw_update, context={"bot": bot})
        try:
            await dp.feed_update(bot=bot, update=update)
        except TelegramRetryAfter as exc:
            logger.warning(
                "Telegram rate limit hit bot_id=%s retry_after=%ss", bot_record.id, exc.retry_after
            )
            raise
        except TelegramForbiddenError as exc:
            logger.info("Telegram forbidden (likely blocked) bot_id=%s: %s", bot_record.id, redact_secrets(str(exc)))
        except TelegramAPIError as exc:
            logger.error("Telegram API error bot_id=%s: %s", bot_record.id, redact_secrets(str(exc)))
            raise

    async def start_polling(self, bot_record: ConnectedBot) -> None:
        if bot_record.id in self._polling_tasks:
            return
        bot, dp = self._ensure_runtime(bot_record)

        async def _runner() -> None:
            try:
                await dp.start_polling(bot, handle_signals=False)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.error(
                    "Polling error for bot_id=%s: %s", bot_record.id, redact_secrets(str(exc))
                )

        self._polling_tasks[bot_record.id] = asyncio.create_task(_runner())
        logger.info("Started polling task for bot_id=%s role=%s", bot_record.id, bot_record.role)

    async def stop_bot(self, bot_id: int) -> None:
        task = self._polling_tasks.pop(bot_id, None)
        if task is not None:
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        bot = self._bots.pop(bot_id, None)
        self._dispatchers.pop(bot_id, None)
        if bot is not None:
            try:
                await bot.session.close()
            except Exception:
                pass

    async def shutdown_all(self) -> None:
        for bot_id in list(set(self._bots) | set(self._polling_tasks)):
            await self.stop_bot(bot_id)
        logger.info("All Telegram bot runtimes shut down cleanly")

    @property
    def active_runtime_count(self) -> int:
        return len(self._bots)
