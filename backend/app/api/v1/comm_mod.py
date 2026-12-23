"""Milestone 6 REST API routes: Broadcasts, Scheduled Messages, Moderation Filters & Force-Join Diagnostics."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_app_settings, require_permission
from app.config import Settings
from app.core.rbac import Permission
from app.db.base import utcnow
from app.db.session import get_db
from app.models.comm_mod import (
    Broadcast,
    BroadcastRecipient,
    ModerationEvent,
    ModerationFilter,
    ScheduledJob,
)
from app.services.audit_service import AuditService
from app.services.comm_mod_service import BroadcastService, ModerationService

router = APIRouter(tags=["comm-mod"])


class BroadcastCreate(BaseModel):
    bot_id: int
    title: str = Field(..., min_length=2, max_length=160)
    message_text: str = Field(..., min_length=1, max_length=4096)
    segment_filters: dict[str, Any] = Field(default_factory=dict)
    excluded_user_ids: list[int] = Field(default_factory=list)
    messages_per_second: int = Field(default=20, ge=1, le=28)


class ScheduledJobCreate(BaseModel):
    bot_id: int
    title: str = Field(..., min_length=2, max_length=160)
    job_type: str = "announcement"
    target_ref: str = "all"
    message_text: str = Field(..., min_length=1, max_length=4096)
    recurrence: str = "once"
    timezone: str = "Asia/Kolkata"
    next_run_at: datetime


class FilterCreate(BaseModel):
    bot_id: int
    chat_id: int | None = None
    filter_type: str
    action: str = "delete"
    config: dict[str, Any] = Field(default_factory=dict)
    whitelist_user_ids: list[int] = Field(default_factory=list)
    user_notice: str = "Your message was blocked by chat moderation rules."


# ---------- Broadcasts ----------
@router.get("/broadcasts")
async def list_broadcasts(
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(Broadcast).where(Broadcast.deleted_at.is_(None)).order_by(Broadcast.id.desc())
        )
    ).scalars().all()
    return [
        {
            "id": b.id,
            "bot_id": b.bot_id,
            "title": b.title,
            "status": b.status,
            "messages_per_second": b.messages_per_second,
            "total_recipients": b.total_recipients,
            "sent_count": b.sent_count,
            "failed_count": b.failed_count,
            "blocked_count": b.blocked_count,
            "skipped_count": b.skipped_count,
            "created_at": b.created_at,
        }
        for b in rows
    ]


@router.post("/broadcasts", status_code=201)
async def create_broadcast(
    payload: BroadcastCreate,
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    b = Broadcast(
        bot_id=payload.bot_id,
        title=payload.title.strip(),
        message_text=payload.message_text,
        segment_filters=payload.segment_filters,
        excluded_user_ids=payload.excluded_user_ids,
        messages_per_second=payload.messages_per_second,
        status="draft",
    )
    db.add(b)
    await db.flush()
    await BroadcastService(db).snapshot_recipients(b)
    await AuditService(db).log(
        action="broadcast.created", target_type="broadcast", target_id=str(b.id), actor=ctx.user,
        details={"title": b.title, "total_recipients": b.total_recipients},
    )
    await db.commit()
    return {"id": b.id, "status": b.status, "total_recipients": b.total_recipients, "skipped_count": b.skipped_count}


@router.post("/broadcasts/{broadcast_id}/{action}")
async def control_broadcast(
    broadcast_id: int,
    action: str,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    b = await db.get(Broadcast, broadcast_id)
    if b is None or b.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    if action == "pause":
        b.status = "paused"
        await db.commit()
    elif action == "cancel":
        b.status = "cancelled"
        await db.commit()
    elif action in ("start", "resume", "retry"):
        if action == "retry":
            failed_rows = (
                await db.execute(
                    select(BroadcastRecipient).where(
                        BroadcastRecipient.broadcast_id == b.id,
                        BroadcastRecipient.status == "failed",
                    )
                )
            ).scalars().all()
            for r in failed_rows:
                r.status = "pending"
            b.failed_count = 0
            b.status = "running"
            await db.commit()
        sender = getattr(request.app.state, "broadcast_sender", None)
        b = await BroadcastService(db, sender=sender).run_broadcast(b)
    else:
        raise HTTPException(status_code=400, detail="Unsupported broadcast action")

    return {
        "id": b.id,
        "status": b.status,
        "sent_count": b.sent_count,
        "failed_count": b.failed_count,
        "blocked_count": b.blocked_count,
        "skipped_count": b.skipped_count,
    }


# ---------- Scheduled Messages ----------
@router.get("/scheduled-jobs")
async def list_jobs(
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ScheduledJob).where(ScheduledJob.deleted_at.is_(None)).order_by(ScheduledJob.next_run_at.asc())
        )
    ).scalars().all()
    return [
        {
            "id": j.id,
            "title": j.title,
            "job_type": j.job_type,
            "recurrence": j.recurrence,
            "timezone": j.timezone,
            "next_run_at": j.next_run_at,
            "status": j.status,
            "message_text": j.message_text,
        }
        for j in rows
    ]


@router.post("/scheduled-jobs", status_code=201)
async def create_job(
    payload: ScheduledJobCreate,
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    j = ScheduledJob(**payload.model_dump())
    db.add(j)
    await db.commit()
    return {"id": j.id, "title": j.title, "status": j.status}


@router.delete("/scheduled-jobs/{job_id}")
async def cancel_job(
    job_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BROADCAST_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    j = await db.get(ScheduledJob, job_id)
    if j is None:
        raise HTTPException(status_code=404, detail="Job not found")
    j.status = "cancelled"
    j.deleted_at = utcnow()
    await db.commit()
    return {"message": "Scheduled job cancelled"}


# ---------- Moderation Filters & Events ----------
@router.get("/moderation/filters")
async def list_filters(
    ctx: AuthContext = Depends(require_permission(Permission.MODERATION_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(ModerationFilter).order_by(ModerationFilter.id.desc()))).scalars().all()
    return [
        {
            "id": f.id,
            "bot_id": f.bot_id,
            "chat_id": f.chat_id,
            "filter_type": f.filter_type,
            "action": f.action,
            "config": f.config,
            "whitelist_user_ids": f.whitelist_user_ids,
            "is_enabled": f.is_enabled,
        }
        for f in rows
    ]


@router.post("/moderation/filters", status_code=201)
async def create_filter(
    payload: FilterCreate,
    ctx: AuthContext = Depends(require_permission(Permission.MODERATION_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    f = ModerationFilter(**payload.model_dump())
    db.add(f)
    await db.commit()
    return {"id": f.id, "filter_type": f.filter_type, "is_enabled": f.is_enabled}


@router.patch("/moderation/filters/{filter_id}/toggle")
async def toggle_filter(
    filter_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.MODERATION_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    f = await db.get(ModerationFilter, filter_id)
    if f is None:
        raise HTTPException(status_code=404, detail="Filter not found")
    f.is_enabled = not f.is_enabled
    await db.commit()
    return {"id": f.id, "is_enabled": f.is_enabled}


@router.get("/moderation/events")
async def list_events(
    limit: int = Query(default=50, ge=1, le=200),
    ctx: AuthContext = Depends(require_permission(Permission.MODERATION_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(ModerationEvent).order_by(ModerationEvent.created_at.desc()).limit(limit))
    ).scalars().all()
    return [
        {
            "id": e.id,
            "telegram_user_id": e.telegram_user_id,
            "filter_type": e.filter_type,
            "action_taken": e.action_taken,
            "reason": e.reason,
            "message_excerpt": e.message_excerpt,
            "created_at": e.created_at,
        }
        for e in rows
    ]


@router.post("/moderation/force-join/check")
async def check_force_join_api(
    bot_id: int,
    channel_chat_id: int,
    telegram_user_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.MODERATION_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    checker = getattr(request.app.state, "membership_checker", None)
    return await ModerationService(db, settings.owner_telegram_id).check_force_join(
        bot_id=bot_id,
        channel_chat_id=channel_chat_id,
        telegram_user_id=telegram_user_id,
        checker=checker,
    )
