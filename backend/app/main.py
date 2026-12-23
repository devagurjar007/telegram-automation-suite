"""FastAPI application entrypoint with lifespan bootstrap, security headers, and graceful shutdown."""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from redis.asyncio import Redis

from app.api.v1.router import api_router
from app.bot.registry import MultiBotRegistry
from app.config import Settings, get_settings
from app.core.crypto import SecretCipher
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.rate_limit import RateLimiter
from app.db.session import dispose_db, get_session_factory, init_db
from app.repositories.bot_repo import BotRepository
from app.services.auth_service import bootstrap_owner_and_roles

logger = logging.getLogger(__name__)


def create_app(
    settings_override: Settings | None = None,
    *,
    auto_bootstrap: bool = True,
    connect_redis: bool = True,
    start_polling_bots: bool = True,
) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        cipher = SecretCipher(settings.encryption_keys_list)
        app.state.settings = settings
        app.state.cipher = cipher
        app.state.rate_limiter = RateLimiter()
        app.state.bot_registry = MultiBotRegistry(settings, cipher)
        app.state.redis = None

        init_db(settings.database_url)

        if connect_redis:
            try:
                client = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=2)
                await client.ping()
                app.state.redis = client
                logger.info("Connected to Redis")
            except Exception:
                logger.warning("Redis unavailable; using in-memory fallback for rate limiting")

        if auto_bootstrap:
            factory = get_session_factory()
            async with factory() as session:
                await bootstrap_owner_and_roles(session, settings)
                if start_polling_bots and settings.telegram_mode == "polling":
                    bots = await BotRepository(session).list_active()
                    for b in bots:
                        if b.is_enabled and b.mode == "polling" and b.status == "active":
                            await app.state.bot_registry.start_polling(b)

        logger.info("%s ready (env=%s tz=%s)", settings.app_name, settings.app_env, settings.default_timezone)
        yield

        await app.state.bot_registry.shutdown_all()
        if app.state.redis is not None:
            await app.state.redis.aclose()
        await dispose_db()
        logger.info("Application shut down cleanly")

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        lifespan=lifespan,
    )

    # Pre-initialize safe defaults for direct TestClient usage without lifespan
    app.state.settings = settings
    app.state.cipher = SecretCipher(settings.encryption_keys_list)
    app.state.rate_limiter = RateLimiter()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Requested-With"],
    )

    @app.middleware("http")
    async def security_and_request_id_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("x-request-id") or str(uuid.uuid4())
        request.state.request_id = req_id
        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
