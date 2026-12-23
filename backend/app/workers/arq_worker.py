"""ARQ background worker skeleton for broadcasts, reminders, retries, and maintenance."""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from arq.connections import RedisSettings
from sqlalchemy import delete

from app.config import get_settings
from app.core.logging import configure_logging
from app.db.session import dispose_db, get_session_factory, init_db
from app.models.bots import TelegramUpdate

logger = logging.getLogger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    init_db(settings.database_url)
    logger.info("ARQ worker started (tz=%s)", settings.default_timezone)


async def shutdown(ctx: dict[str, Any]) -> None:
    await dispose_db()
    logger.info("ARQ worker stopped cleanly")


async def heartbeat(ctx: dict[str, Any]) -> dict[str, str]:
    now = datetime.now(UTC).isoformat()
    redis = ctx.get("redis")
    if redis is not None:
        await redis.set("worker:heartbeat", now, ex=120)
    return {"status": "ok", "ts": now}


async def prune_old_updates(ctx: dict[str, Any]) -> dict[str, int]:
    """Removes raw processed telegram_updates older than configured retention days."""
    settings = get_settings()
    cutoff = datetime.now(UTC) - timedelta(days=settings.update_retention_days)
    factory = get_session_factory()
    async with factory() as session:
        result = await session.execute(
            delete(TelegramUpdate).where(
                TelegramUpdate.status == "processed",
                TelegramUpdate.received_at < cutoff,
            )
        )
        await session.commit()
        deleted = result.rowcount or 0
    logger.info("Pruned %s processed telegram_updates older than %s days", deleted, settings.update_retention_days)
    return {"deleted": deleted}


class WorkerSettings:
    functions = [heartbeat, prune_old_updates]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10
    job_timeout = 300
