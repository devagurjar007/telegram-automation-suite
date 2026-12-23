"""Milestone 2 REST API routes: welcomes, menus, templates, auto-replies, segments, and basic analytics."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.rbac import Permission
from app.db.base import utcnow
from app.db.session import get_db
from app.models.core_bot import (
    AutoReplyLog,
    AutoReplyRule,
    MessageTemplate,
    UserSegment,
    WelcomeMessage,
)
from app.schemas.common import MessageResponse
from app.schemas.core_bot import (
    AutoReplyCreateRequest,
    AutoReplyLogOut,
    AutoReplyOut,
    AutoReplyTestRequest,
    AutoReplyUpdateRequest,
    BasicAnalyticsOut,
    MenuCreateRequest,
    MenuItemsReplaceRequest,
    MenuOut,
    MenuUpdateRequest,
    SegmentCreateRequest,
    SegmentFilters,
    SegmentOut,
    TemplateCreateRequest,
    TemplateOut,
    TemplateUpdateRequest,
    WelcomeCreateRequest,
    WelcomeOut,
    WelcomePreviewRequest,
    WelcomeUpdateRequest,
)
from app.services.audit_service import AuditService
from app.services.core_bot_service import (
    AutoReplyService,
    MenuService,
    TemplateService,
    WelcomeService,
    count_segment_users,
    get_basic_analytics,
    render_placeholders,
    serialize_menu,
    slugify,
)

router = APIRouter(tags=["core-bot"])


def _ser_welcome(w: WelcomeMessage) -> WelcomeOut:
    return WelcomeOut(
        id=w.id,
        bot_id=w.bot_id,
        name=w.name,
        audience=w.audience,
        audience_tag_slug=w.audience_tag_slug,
        language=w.language,
        text=w.text,
        media_type=w.media_type,
        media_url=w.media_url,
        media_file_id=w.media_file_id,
        buttons=list(w.buttons or []),
        open_menu_id=w.open_menu_id,
        confirmation_text=w.confirmation_text,
        status=w.status,
        version=w.version,
        is_default=w.is_default,
        published_at=w.published_at,
        updated_at=w.updated_at,
    )


def _ser_template(t: MessageTemplate) -> TemplateOut:
    return TemplateOut(
        id=t.id,
        slug=t.slug,
        name=t.name,
        category=t.category,
        language=t.language,
        text=t.text,
        media_type=t.media_type,
        media_url=t.media_url,
        buttons=list(t.buttons or []),
        is_enabled=t.is_enabled,
        updated_at=t.updated_at,
    )


def _ser_ar(r: AutoReplyRule) -> AutoReplyOut:
    return AutoReplyOut(
        id=r.id,
        bot_id=r.bot_id,
        name=r.name,
        match_type=r.match_type,
        triggers=list(r.triggers or []),
        case_sensitive=r.case_sensitive,
        priority=r.priority,
        required_tag_slug=r.required_tag_slug,
        language=r.language,
        response_text=r.response_text,
        media_type=r.media_type,
        media_url=r.media_url,
        buttons=list(r.buttons or []),
        open_menu_id=r.open_menu_id,
        delay_seconds=r.delay_seconds,
        active_from_hhmm=r.active_from_hhmm,
        active_to_hhmm=r.active_to_hhmm,
        is_enabled=r.is_enabled,
        hit_count=r.hit_count,
        updated_at=r.updated_at,
    )


# ---------- Welcome Messages ----------
@router.get("/welcomes", response_model=list[WelcomeOut])
async def list_welcomes(
    bot_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[WelcomeOut]:
    rows = await WelcomeService(db).list_welcomes(bot_id)
    return [_ser_welcome(w) for w in rows]


@router.post("/welcomes", response_model=WelcomeOut, status_code=201)
async def create_welcome(
    payload: WelcomeCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> WelcomeOut:
    w = await WelcomeService(db).create(payload, ctx.user)
    return _ser_welcome(w)


@router.patch("/welcomes/{welcome_id}", response_model=WelcomeOut)
async def update_welcome(
    welcome_id: int,
    payload: WelcomeUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> WelcomeOut:
    w = await db.get(WelcomeMessage, welcome_id)
    if w is None or w.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Welcome message not found")
    updated = await WelcomeService(db).update(w, payload, ctx.user)
    return _ser_welcome(updated)


@router.delete("/welcomes/{welcome_id}", response_model=MessageResponse)
async def delete_welcome(
    welcome_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    w = await db.get(WelcomeMessage, welcome_id)
    if w is None or w.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Welcome message not found")
    w.deleted_at = utcnow()
    w.status = "disabled"
    await AuditService(db).log(
        action="welcome.deleted", target_type="welcome_message", target_id=str(w.id), actor=ctx.user
    )
    await db.commit()
    return MessageResponse(message="Welcome message deleted")


@router.post("/welcomes/preview")
async def preview_welcome(
    payload: WelcomePreviewRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
) -> dict[str, str]:
    rendered = render_placeholders(
        payload.text,
        {
            "first_name": payload.first_name,
            "username": f"@{payload.username.lstrip('@')}" if payload.username else "",
            "user_id": payload.user_id,
            "ref": payload.ref,
            "course": payload.course,
            "batch": payload.batch,
        },
    )
    return {"rendered_text": rendered}


# ---------- Menus ----------
@router.get("/menus", response_model=list[MenuOut])
async def list_menus(
    bot_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[MenuOut]:
    rows = await MenuService(db).list_menus(bot_id)
    all_ids = {m.id for m in rows}
    return [serialize_menu(m, all_ids) for m in rows]


@router.post("/menus", response_model=MenuOut, status_code=201)
async def create_menu(
    payload: MenuCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MenuOut:
    svc = MenuService(db)
    menu = await svc.create(payload, ctx.user)
    all_ids = {m.id for m in await svc.list_menus(menu.bot_id)}
    return serialize_menu(menu, all_ids)


@router.patch("/menus/{menu_id}", response_model=MenuOut)
async def update_menu(
    menu_id: int,
    payload: MenuUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MenuOut:
    svc = MenuService(db)
    menu = await svc.get_menu(menu_id)
    if menu is None:
        raise HTTPException(status_code=404, detail="Menu not found")
    updated = await svc.update(menu, payload, ctx.user)
    all_ids = {m.id for m in await svc.list_menus(updated.bot_id)}
    return serialize_menu(updated, all_ids)


@router.post("/menus/{menu_id}/duplicate", response_model=MenuOut, status_code=201)
async def duplicate_menu(
    menu_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MenuOut:
    svc = MenuService(db)
    menu = await svc.get_menu(menu_id)
    if menu is None:
        raise HTTPException(status_code=404, detail="Menu not found")
    clone = await svc.duplicate(menu, ctx.user)
    all_ids = {m.id for m in await svc.list_menus(clone.bot_id)}
    return serialize_menu(clone, all_ids)


@router.put("/menus/{menu_id}/items", response_model=MenuOut)
async def replace_menu_items(
    menu_id: int,
    payload: MenuItemsReplaceRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MenuOut:
    svc = MenuService(db)
    menu = await svc.get_menu(menu_id)
    if menu is None:
        raise HTTPException(status_code=404, detail="Menu not found")
    updated = await svc.replace_items(menu, payload.items, ctx.user)
    all_ids = {m.id for m in await svc.list_menus(updated.bot_id)}
    return serialize_menu(updated, all_ids)


@router.delete("/menus/{menu_id}", response_model=MessageResponse)
async def delete_menu(
    menu_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    menu = await MenuService(db).get_menu(menu_id)
    if menu is None:
        raise HTTPException(status_code=404, detail="Menu not found")
    menu.deleted_at = utcnow()
    menu.is_enabled = False
    await AuditService(db).log(
        action="menu.deleted", target_type="menu", target_id=str(menu.id), actor=ctx.user
    )
    await db.commit()
    return MessageResponse(message="Menu deleted")


# ---------- Templates ----------
@router.get("/templates", response_model=list[TemplateOut])
async def list_templates(
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[TemplateOut]:
    rows = await TemplateService(db).list_all()
    return [_ser_template(t) for t in rows]


@router.post("/templates", response_model=TemplateOut, status_code=201)
async def create_template(
    payload: TemplateCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> TemplateOut:
    t = await TemplateService(db).create(payload, ctx.user)
    return _ser_template(t)


@router.patch("/templates/{template_id}", response_model=TemplateOut)
async def update_template(
    template_id: int,
    payload: TemplateUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> TemplateOut:
    t = await db.get(MessageTemplate, template_id)
    if t is None or t.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Template not found")
    updated = await TemplateService(db).update(t, payload, ctx.user)
    return _ser_template(updated)


@router.delete("/templates/{template_id}", response_model=MessageResponse)
async def delete_template(
    template_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    t = await db.get(MessageTemplate, template_id)
    if t is None or t.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Template not found")
    t.deleted_at = utcnow()
    t.is_enabled = False
    await db.commit()
    return MessageResponse(message="Template deleted")


# ---------- Auto-Replies ----------
@router.get("/auto-replies", response_model=list[AutoReplyOut])
async def list_auto_replies(
    bot_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[AutoReplyOut]:
    rows = await AutoReplyService(db).list_rules(bot_id)
    return [_ser_ar(r) for r in rows]


@router.post("/auto-replies", response_model=AutoReplyOut, status_code=201)
async def create_auto_reply(
    payload: AutoReplyCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> AutoReplyOut:
    r = await AutoReplyService(db).create(payload, ctx.user)
    return _ser_ar(r)


@router.patch("/auto-replies/{rule_id}", response_model=AutoReplyOut)
async def update_auto_reply(
    rule_id: int,
    payload: AutoReplyUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> AutoReplyOut:
    r = await db.get(AutoReplyRule, rule_id)
    if r is None or r.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Auto-reply rule not found")
    updated = await AutoReplyService(db).update(r, payload, ctx.user)
    return _ser_ar(updated)


@router.delete("/auto-replies/{rule_id}", response_model=MessageResponse)
async def delete_auto_reply(
    rule_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    r = await db.get(AutoReplyRule, rule_id)
    if r is None or r.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Auto-reply rule not found")
    r.deleted_at = utcnow()
    r.is_enabled = False
    await db.commit()
    return MessageResponse(message="Auto-reply rule deleted")


@router.post("/auto-replies/test")
async def test_auto_reply(
    payload: AutoReplyTestRequest,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, object]:
    matched = await AutoReplyService(db).match_rule(
        bot_id=payload.bot_id,
        text=payload.sample_text,
        user_language=payload.language,
        user_tag_slugs=set(payload.user_tags),
        record_hit=False,
    )
    if matched is None:
        return {"matched": False, "rule": None, "trigger": None}
    rule, trigger = matched
    return {
        "matched": True,
        "trigger": trigger,
        "rule": _ser_ar(rule),
    }


@router.get("/auto-replies/logs", response_model=list[AutoReplyLogOut])
async def list_auto_reply_logs(
    bot_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[AutoReplyLogOut]:
    stmt = select(AutoReplyLog).order_by(AutoReplyLog.created_at.desc(), AutoReplyLog.id.desc()).limit(limit)
    if bot_id is not None:
        stmt = stmt.where(AutoReplyLog.bot_id == bot_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        AutoReplyLogOut(
            id=r.id,
            bot_id=r.bot_id,
            rule_id=r.rule_id,
            telegram_user_id=r.telegram_user_id,
            matched_text=r.matched_text,
            matched_trigger=r.matched_trigger,
            created_at=r.created_at,
        )
        for r in rows
    ]


# ---------- Dynamic Segments ----------
@router.get("/segments", response_model=list[SegmentOut])
async def list_segments(
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[SegmentOut]:
    rows = (
        await db.execute(
            select(UserSegment)
            .where(UserSegment.deleted_at.is_(None))
            .order_by(UserSegment.name.asc())
        )
    ).scalars().all()
    out: list[SegmentOut] = []
    for seg in rows:
        count = await count_segment_users(db, seg.filters or {})
        out.append(
            SegmentOut(
                id=seg.id,
                slug=seg.slug,
                name=seg.name,
                description=seg.description,
                filters=seg.filters or {},
                matching_users=count,
                updated_at=seg.updated_at,
            )
        )
    return out


@router.post("/segments", response_model=SegmentOut, status_code=201)
async def create_segment(
    payload: SegmentCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> SegmentOut:
    slug = slugify(payload.name, 80)
    exists = (
        await db.execute(
            select(UserSegment).where(UserSegment.slug == slug, UserSegment.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail=f"Segment '{slug}' already exists")
    seg = UserSegment(
        slug=slug,
        name=payload.name.strip(),
        description=payload.description.strip(),
        filters=payload.filters.model_dump(),
    )
    db.add(seg)
    await db.flush()
    await AuditService(db).log(
        action="segment.created",
        target_type="user_segment",
        target_id=slug,
        actor=ctx.user,
        details={"name": seg.name},
    )
    await db.commit()
    count = await count_segment_users(db, seg.filters)
    return SegmentOut(
        id=seg.id,
        slug=seg.slug,
        name=seg.name,
        description=seg.description,
        filters=seg.filters,
        matching_users=count,
        updated_at=seg.updated_at,
    )


@router.post("/segments/preview")
async def preview_segment(
    filters: SegmentFilters,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    count = await count_segment_users(db, filters.model_dump())
    return {"matching_users": count}


@router.delete("/segments/{segment_id}", response_model=MessageResponse)
async def delete_segment(
    segment_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    seg = await db.get(UserSegment, segment_id)
    if seg is None or seg.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Segment not found")
    seg.deleted_at = utcnow()
    await db.commit()
    return MessageResponse(message="Segment deleted")


# ---------- Basic Bot Analytics ----------
@router.get("/analytics/basic", response_model=BasicAnalyticsOut)
async def basic_analytics(
    bot_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.OVERVIEW_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> BasicAnalyticsOut:
    return await get_basic_analytics(db, bot_id)
