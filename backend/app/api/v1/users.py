"""Students / Telegram users & tags API router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_client_ip, require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.repositories.user_repo import UserRepository
from app.schemas.common import PageResponse
from app.schemas.users import (
    TagCreateRequest,
    TagOut,
    TelegramUserOut,
    UserBanRequest,
    UserUpdateRequest,
)
from app.services.user_service import UserService, serialize_user

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=PageResponse[TelegramUserOut])
async def list_users(
    bot_id: int | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    is_banned: bool | None = Query(default=None),
    is_blocked: bool | None = Query(default=None),
    tag_slug: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> PageResponse[TelegramUserOut]:
    rows, total = await UserRepository(db).list_users(
        bot_id=bot_id,
        search=search,
        is_banned=is_banned,
        is_blocked=is_blocked,
        tag_slug=tag_slug,
        limit=limit,
        offset=offset,
    )
    return PageResponse(
        items=[serialize_user(u) for u in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/tags/all", response_model=list[TagOut])
async def list_tags(
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[TagOut]:
    tags = await UserRepository(db).list_tags()
    return [
        TagOut(id=t.id, slug=t.slug, name=t.name, color=t.color, description=t.description)
        for t in tags
    ]


@router.post("/tags", response_model=TagOut, status_code=201)
async def create_tag(
    payload: TagCreateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> TagOut:
    tag = await UserService(db).create_tag(
        name=payload.name,
        color=payload.color,
        description=payload.description,
        actor=ctx.user,
        ip_address=get_client_ip(request),
    )
    return TagOut(id=tag.id, slug=tag.slug, name=tag.name, color=tag.color, description=tag.description)


@router.get("/{user_id}", response_model=TelegramUserOut)
async def get_user(
    user_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> TelegramUserOut:
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return serialize_user(user)


@router.patch("/{user_id}", response_model=TelegramUserOut)
async def update_user_profile(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> TelegramUserOut:
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    updated = await UserService(db).update_profile(
        user, payload, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_user(updated)


@router.post("/{user_id}/ban", response_model=TelegramUserOut)
async def ban_or_unban_user(
    user_id: int,
    payload: UserBanRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_BAN.value)),
    db: AsyncSession = Depends(get_db),
) -> TelegramUserOut:
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    updated = await UserService(db).set_banned(
        user,
        banned=payload.banned,
        reason=payload.reason,
        actor=ctx.user,
        ip_address=get_client_ip(request),
    )
    return serialize_user(updated)


@router.post("/{user_id}/tags/{tag_id}", response_model=TelegramUserOut)
async def assign_tag(
    user_id: int,
    tag_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> TelegramUserOut:
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    updated = await UserService(db).assign_tag(
        user, tag_id, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_user(updated)


@router.delete("/{user_id}/tags/{tag_id}", response_model=TelegramUserOut)
async def remove_tag(
    user_id: int,
    tag_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> TelegramUserOut:
    user = await UserRepository(db).get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    updated = await UserService(db).remove_tag(
        user, tag_id, actor=ctx.user, ip_address=get_client_ip(request)
    )
    return serialize_user(updated)
