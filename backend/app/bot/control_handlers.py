"""Owner Control Bot handlers — strictly restricted to numeric OWNER_TELEGRAM_ID."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from app.config import Settings
from app.core.crypto import SecretCipher
from app.db.session import get_session_factory
from app.services.auth_service import AuthService
from app.services.stats_service import get_overview_stats

logger = logging.getLogger(__name__)


def build_control_router(settings: Settings, cipher: SecretCipher) -> Router:
    router = Router(name="owner_control_router")

    def _is_owner(message: Message) -> bool:
        return (
            message.from_user is not None
            and int(message.from_user.id) == int(settings.owner_telegram_id)
        )

    @router.message()
    async def guard_non_owner(message: Message) -> None:
        if not _is_owner(message):
            uid = message.from_user.id if message.from_user else None
            logger.warning("Unauthorized access attempt on Owner Control Bot user_id=%s", uid)
            await message.answer("Access denied. This bot is restricted to its private owner.")
            return

        text = (message.text or "").strip()
        cmd = text.split()[0].split("@")[0].lower() if text.startswith("/") else ""

        if cmd in ("/start", "/help", "/admin"):
            await message.answer(
                "<b>Owner Control Bot</b>\n\n"
                "Commands:\n"
                "• /stats — Real database overview\n"
                "• /login — One-time dashboard login token (5 min TTL)\n"
                "• /health — System status summary\n"
                "• /help — Show this menu"
            )
            return

        if cmd == "/stats":
            factory = get_session_factory()
            async with factory() as session:
                stats = await get_overview_stats(session)
            await message.answer(
                "<b>System Snapshot</b>\n"
                f"• Connected bots: {stats.active_bots}/{stats.total_bots} active\n"
                f"• Users: {stats.total_users} total ({stats.active_users_7d} active 7d)\n"
                f"• New today ({stats.timezone}): {stats.new_users_today}\n"
                f"• Blocked: {stats.blocked_users} | Banned: {stats.banned_users}\n"
                f"• Updates (24h): {stats.updates_received_24h} ({stats.updates_failed_24h} failed)"
            )
            return

        if cmd == "/login":
            factory = get_session_factory()
            async with factory() as session:
                token = await AuthService(session, settings, cipher).issue_owner_magic_link_token(
                    settings.owner_telegram_id
                )
            await message.answer(
                "<b>One-Time Dashboard Login Token</b>\n"
                "Expires in 5 minutes and works once:\n\n"
                f"<code>{token}</code>\n\n"
                "Paste it under 'Control Bot Token Login' on the dashboard sign-in screen. "
                "Never share this token."
            )
            return

        if cmd == "/health":
            await message.answer(
                f"<b>Status:</b> Running\n"
                f"<b>Environment:</b> {settings.app_env}\n"
                f"<b>Mode:</b> {settings.telegram_mode}\n"
                f"<b>Timezone:</b> {settings.default_timezone}"
            )
            return

        await message.answer("Unknown command. Use /help to list owner commands.")

    return router


def build_control_command_router_helpers() -> type[Command]:
    return Command
