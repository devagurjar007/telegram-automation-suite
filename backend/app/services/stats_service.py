"""Real observable statistics service (never fabricates unexposed Telegram metrics)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.bots import ConnectedBot, TelegramUpdate
from app.models.system import ActivityLog, OwnerSettings
from app.models.users import TelegramUser
from app.schemas.settings import ActivityLogOut, OverviewStatsOut


async def get_overview_stats(session: AsyncSession) -> OverviewStatsOut:
    owner_settings = await session.get(OwnerSettings, 1)
    tz_name = owner_settings.default_timezone if owner_settings else "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now_utc = datetime.now(UTC)
    start_of_today_local = now_utc.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start_of_today_utc = start_of_today_local.astimezone(UTC)
    seven_days_ago = now_utc - timedelta(days=7)
    one_day_ago = now_utc - timedelta(hours=24)

    total_bots = int(
        (
            await session.execute(
                select(func.count(ConnectedBot.id)).where(ConnectedBot.deleted_at.is_(None))
            )
        ).scalar_one()
    )
    active_bots = int(
        (
            await session.execute(
                select(func.count(ConnectedBot.id)).where(
                    ConnectedBot.deleted_at.is_(None),
                    ConnectedBot.status == "active",
                    ConnectedBot.is_enabled.is_(True),
                )
            )
        ).scalar_one()
    )
    total_users = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(TelegramUser.deleted_at.is_(None))
            )
        ).scalar_one()
    )
    active_users_7d = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.last_seen_at >= seven_days_ago,
                )
            )
        ).scalar_one()
    )
    new_users_today = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.first_seen_at >= start_of_today_utc,
                )
            )
        ).scalar_one()
    )
    blocked_users = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.is_blocked.is_(True),
                )
            )
        ).scalar_one()
    )
    banned_users = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.is_banned.is_(True),
                )
            )
        ).scalar_one()
    )
    updates_received_24h = int(
        (
            await session.execute(
                select(func.count(TelegramUpdate.id)).where(
                    TelegramUpdate.received_at >= one_day_ago
                )
            )
        ).scalar_one()
    )
    updates_failed_24h = int(
        (
            await session.execute(
                select(func.count(TelegramUpdate.id)).where(
                    TelegramUpdate.received_at >= one_day_ago,
                    TelegramUpdate.status == "failed",
                )
            )
        ).scalar_one()
    )

    recent_rows = (
        await session.execute(
            select(ActivityLog)
            .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
            .limit(8)
        )
    ).scalars().all()

    recent_activity = [
        ActivityLogOut(
            id=r.id,
            actor_label=r.actor_label,
            actor_telegram_id=r.actor_telegram_id,
            action=r.action,
            target_type=r.target_type,
            target_id=r.target_id,
            details=r.details or {},
            ip_address=r.ip_address,
            created_at=r.created_at,
        )
        for r in recent_rows
    ]

    return OverviewStatsOut(
        total_bots=total_bots,
        active_bots=active_bots,
        total_users=total_users,
        active_users_7d=active_users_7d,
        new_users_today=new_users_today,
        blocked_users=blocked_users,
        banned_users=banned_users,
        updates_received_24h=updates_received_24h,
        updates_failed_24h=updates_failed_24h,
        recent_activity=recent_activity,
        timezone=tz_name,
        notes=[
            "Counts reflect real persisted database records only.",
            "Blocked users are detected only when Telegram rejects an outgoing message with 403.",
            "Read receipts are not exposed by the Telegram Bot API and are never estimated.",
        ],
    )
