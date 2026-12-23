"""Connected bots management API (tokens are NEVER returned in responses)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_app_settings,
    get_cipher,
    get_client_ip,
    require_permission,
)
from app.config import Settings
from app.core.crypto import SecretCipher
from app.core.rbac import Permission
from app.db.session import get_db
from app.repositories.bot_repo import BotRepository
from app.schemas.bots import (
    BotCreateRequest,
    BotOut,
    BotRotateTokenRequest,
    BotSettingsUpdate,
    BotUpdateRequest,
)
from app.schemas.common import MessageResponse
from app.services.bot_service import BotService, serialize_bot

router = APIRouter(prefix="/bots", tags=["bots"])


@router.get("", response_model=list[BotOut])
async def list_bots(
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[BotOut]:
    bots = await BotRepository(db).list_active()
    return [serialize_bot(b) for b in bots]


@router.get("/{bot_id}", response_model=BotOut)
async def get_bot(
    bot_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> BotOut:
    bot = await BotRepository(db).get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    return serialize_bot(bot)


@router.post("", response_model=BotOut, status_code=201)
async def create_bot(
    payload: BotCreateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_TOKENS_ROTATE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> BotOut:
    verifier = getattr(request.app.state, "telegram_verifier", None)
    bot = await BotService(db, settings, cipher, verifier=verifier).register_bot(
        payload, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_bot(bot)


@router.patch("/{bot_id}", response_model=BotOut)
async def update_bot(
    bot_id: int,
    payload: BotUpdateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> BotOut:
    repo = BotRepository(db)
    bot = await repo.get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    updated = await BotService(db, settings, cipher).update_bot(
        bot, payload, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_bot(updated)


@router.put("/{bot_id}/settings", response_model=BotOut)
async def update_bot_settings(
    bot_id: int,
    payload: BotSettingsUpdate,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> BotOut:
    repo = BotRepository(db)
    bot = await repo.get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    updated = await BotService(db, settings, cipher).update_settings(
        bot, payload, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_bot(updated)


@router.post("/{bot_id}/verify", response_model=BotOut)
async def verify_bot(
    bot_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> BotOut:
    bot = await BotRepository(db).get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    verifier = getattr(request.app.state, "telegram_verifier", None)
    verified = await BotService(db, settings, cipher, verifier=verifier).verify_bot(
        bot, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_bot(verified)


@router.post("/{bot_id}/rotate-token", response_model=BotOut)
async def rotate_bot_token(
    bot_id: int,
    payload: BotRotateTokenRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_TOKENS_ROTATE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> BotOut:
    bot = await BotRepository(db).get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    verifier = getattr(request.app.state, "telegram_verifier", None)
    rotated = await BotService(db, settings, cipher, verifier=verifier).rotate_token(
        bot,
        payload.bot_token,
        verify_with_telegram=payload.verify_with_telegram,
        actor=ctx.user,
        ip_address=get_client_ip(request),
    )
    bot_registry = getattr(request.app.state, "bot_registry", None)
    if bot_registry is not None:
        await bot_registry.stop_bot(bot.id)
    return serialize_bot(rotated)


@router.post("/{bot_id}/sync-webhook")
async def sync_webhook(
    bot_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_TOKENS_ROTATE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> dict[str, object]:
    bot = await BotRepository(db).get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    verifier = getattr(request.app.state, "telegram_verifier", None)
    return await BotService(db, settings, cipher, verifier=verifier).sync_webhook(
        bot, actor=ctx.user, ip_address=get_client_ip(request)
    )


@router.delete("/{bot_id}", response_model=MessageResponse)
async def delete_bot(
    bot_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_TOKENS_ROTATE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> MessageResponse:
    bot = await BotRepository(db).get_by_id(bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")
    await BotService(db, settings, cipher).soft_delete_bot(
        bot, actor=ctx.user, ip_address=get_client_ip(request)
    )
    bot_registry = getattr(request.app.state, "bot_registry", None)
    if bot_registry is not None:
        await bot_registry.stop_bot(bot.id)
    return MessageResponse(message="Bot removed")
