"""Milestone 7 REST API routes: Workflows, Referrals, Coupons, Unified Analytics, Backups & Guarded AI."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_app_settings, require_owner, require_permission
from app.config import Settings
from app.core.rbac import Permission
from app.db.base import utcnow
from app.db.session import get_db
from app.models.advanced import (
    AIUsageLog,
    AutomationWorkflow,
    Coupon,
    CouponRedemption,
    Referral,
    WorkflowExecution,
)
from app.models.system import BackupRecord
from app.services.advanced_service import (
    ALLOWED_NODE_TYPES,
    ALLOWED_TRIGGER_TYPES,
    AIService,
    BackupService,
    CouponService,
    ReferralService,
    WorkflowService,
    get_advanced_analytics,
)
from app.services.audit_service import AuditService
from app.storage.adapter import LocalDiskStorageAdapter

router = APIRouter(tags=["advanced"])


# ---------- Schemas ----------
class WorkflowNodeIn(BaseModel):
    node_key: str = Field(..., min_length=1, max_length=64)
    node_type: str
    config: dict[str, Any] = Field(default_factory=dict)
    next_node_key: str | None = None
    fallback_node_key: str | None = None
    order_index: int = 0


class WorkflowCreate(BaseModel):
    bot_id: int
    name: str = Field(..., min_length=2, max_length=140)
    trigger_type: str = "start"
    trigger_value: str = ""
    max_steps: int = Field(default=20, ge=1, le=100)
    is_enabled: bool = False
    nodes: list[WorkflowNodeIn] = Field(default_factory=list)


class WorkflowRunIn(BaseModel):
    telegram_user_id: int
    dry_run: bool = True
    context: dict[str, Any] = Field(default_factory=dict)


class ReferralCreate(BaseModel):
    bot_id: int
    referral_code: str = Field(..., min_length=2, max_length=64)
    inviter_user_id: int
    invited_user_id: int
    reward_note: str = ""


class CouponCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=64)
    discount_type: str = "stars_off"  # stars_off | free_access
    discount_stars: int = Field(default=0, ge=0)
    product_id: int | None = None
    max_uses: int | None = Field(default=None, ge=1)
    one_per_user: bool = True
    expires_at: datetime | None = None
    is_enabled: bool = True


class CouponRedeemIn(BaseModel):
    code: str
    telegram_user_id: int
    price_stars: int = Field(..., ge=0)
    product_id: int | None = None
    order_ref: str | None = None
    dry_run: bool = False


class BackupCreateIn(BaseModel):
    notes: str = ""


class AITestIn(BaseModel):
    task_type: str = "draft_reply"
    prompt: str = Field(..., min_length=2, max_length=2000)


# ---------- Workflows ----------
@router.get("/workflows")
async def list_workflows(
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(AutomationWorkflow)
            .where(AutomationWorkflow.deleted_at.is_(None))
            .order_by(AutomationWorkflow.id.desc())
        )
    ).scalars().all()
    return {
        "allowed_node_types": sorted(ALLOWED_NODE_TYPES),
        "allowed_trigger_types": sorted(ALLOWED_TRIGGER_TYPES),
        "items": [
            {
                "id": w.id,
                "bot_id": w.bot_id,
                "name": w.name,
                "trigger_type": w.trigger_type,
                "trigger_value": w.trigger_value,
                "version": w.version,
                "max_steps": w.max_steps,
                "is_enabled": w.is_enabled,
                "nodes": [
                    {
                        "id": n.id,
                        "node_key": n.node_key,
                        "node_type": n.node_type,
                        "config": n.config or {},
                        "next_node_key": n.next_node_key,
                        "fallback_node_key": n.fallback_node_key,
                        "order_index": n.order_index,
                    }
                    for n in w.nodes
                ],
                "created_at": w.created_at,
            }
            for w in rows
        ],
    }


@router.post("/workflows", status_code=201)
async def create_workflow(
    payload: WorkflowCreate,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    tt = payload.trigger_type.strip().lower()
    if tt not in ALLOWED_TRIGGER_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid trigger_type: {tt}")
    wf = AutomationWorkflow(
        bot_id=payload.bot_id,
        name=payload.name.strip(),
        trigger_type=tt,
        trigger_value=payload.trigger_value.strip(),
        max_steps=payload.max_steps,
        is_enabled=payload.is_enabled,
    )
    db.add(wf)
    await db.flush()
    try:
        if payload.nodes:
            await WorkflowService(db).replace_nodes(wf, [n.model_dump() for n in payload.nodes])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await AuditService(db).log(
        action="workflow.created",
        target_type="automation_workflow",
        target_id=str(wf.id),
        actor=ctx.user,
        details={"name": wf.name, "nodes": len(payload.nodes)},
    )
    await db.commit()
    return {"id": wf.id, "name": wf.name, "version": wf.version, "is_enabled": wf.is_enabled}


@router.put("/workflows/{workflow_id}/nodes")
async def replace_workflow_nodes(
    workflow_id: int,
    nodes: list[WorkflowNodeIn],
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    wf = await db.get(AutomationWorkflow, workflow_id)
    if wf is None or wf.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    try:
        created = await WorkflowService(db).replace_nodes(wf, [n.model_dump() for n in nodes])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await AuditService(db).log(
        action="workflow.nodes_updated",
        target_type="automation_workflow",
        target_id=str(wf.id),
        actor=ctx.user,
        details={"count": len(created), "version": wf.version},
    )
    await db.commit()
    return {"id": wf.id, "version": wf.version, "node_count": len(created)}


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(
    workflow_id: int,
    payload: WorkflowRunIn,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    wf = await db.get(AutomationWorkflow, workflow_id)
    if wf is None or wf.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    exe = await WorkflowService(db).execute_workflow(
        wf,
        payload.telegram_user_id,
        context=payload.context,
        dry_run=payload.dry_run,
    )
    await db.commit()
    return {
        "execution_id": exe.id,
        "status": exe.status,
        "is_dry_run": exe.is_dry_run,
        "steps_executed": exe.steps_executed,
        "trace": exe.trace,
    }


@router.get("/workflows/{workflow_id}/executions")
async def list_workflow_executions(
    workflow_id: int,
    limit: int = Query(default=25, ge=1, le=100),
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.workflow_id == workflow_id)
            .order_by(WorkflowExecution.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": e.id,
            "telegram_user_id": e.telegram_user_id,
            "is_dry_run": e.is_dry_run,
            "status": e.status,
            "steps_executed": e.steps_executed,
            "trace": e.trace,
            "created_at": e.created_at,
        }
        for e in rows
    ]


@router.delete("/workflows/{workflow_id}")
async def delete_workflow(
    workflow_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.BOTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    wf = await db.get(AutomationWorkflow, workflow_id)
    if wf is None or wf.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    wf.deleted_at = utcnow()
    wf.is_enabled = False
    await db.commit()
    return {"deleted": True, "id": wf.id}


# ---------- Referrals ----------
@router.get("/referrals")
async def list_referrals(
    ctx: AuthContext = Depends(require_permission(Permission.USERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Referral).order_by(Referral.id.desc()).limit(200))).scalars().all()
    return [
        {
            "id": r.id,
            "bot_id": r.bot_id,
            "referral_code": r.referral_code,
            "inviter_user_id": r.inviter_user_id,
            "invited_user_id": r.invited_user_id,
            "status": r.status,
            "reward_note": r.reward_note,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.post("/referrals", status_code=201)
async def create_referral(
    payload: ReferralCreate,
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        ref = await ReferralService(db).record_referral(
            bot_id=payload.bot_id,
            referral_code=payload.referral_code,
            inviter_user_id=payload.inviter_user_id,
            invited_user_id=payload.invited_user_id,
            reward_note=payload.reward_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await AuditService(db).log(
        action="referral.recorded",
        target_type="referral",
        target_id=str(ref.id),
        actor=ctx.user,
        details={"code": ref.referral_code, "inviter": ref.inviter_user_id, "invited": ref.invited_user_id},
    )
    await db.commit()
    return {"id": ref.id, "status": ref.status, "referral_code": ref.referral_code}


@router.patch("/referrals/{referral_id}/status")
async def update_referral_status(
    referral_id: int,
    status: str = Query(..., pattern="^(pending|qualified|rewarded)$"),
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EDIT.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ref = await db.get(Referral, referral_id)
    if ref is None:
        raise HTTPException(status_code=404, detail="Referral not found")
    ref.status = status
    await db.commit()
    return {"id": ref.id, "status": ref.status}


# ---------- Coupons ----------
@router.get("/coupons")
async def list_coupons(
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    coupons = (
        await db.execute(select(Coupon).where(Coupon.deleted_at.is_(None)).order_by(Coupon.id.desc()))
    ).scalars().all()
    redemptions = (
        await db.execute(select(CouponRedemption).order_by(CouponRedemption.id.desc()).limit(100))
    ).scalars().all()
    return {
        "coupons": [
            {
                "id": c.id,
                "code": c.code,
                "discount_type": c.discount_type,
                "discount_stars": c.discount_stars,
                "product_id": c.product_id,
                "max_uses": c.max_uses,
                "used_count": c.used_count,
                "one_per_user": c.one_per_user,
                "expires_at": c.expires_at,
                "is_enabled": c.is_enabled,
            }
            for c in coupons
        ],
        "redemptions": [
            {
                "id": r.id,
                "coupon_id": r.coupon_id,
                "telegram_user_id": r.telegram_user_id,
                "order_ref": r.order_ref,
                "discount_applied_stars": r.discount_applied_stars,
                "redeemed_at": r.redeemed_at,
            }
            for r in redemptions
        ],
    }


@router.post("/coupons", status_code=201)
async def create_coupon(
    payload: CouponCreate,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    code = payload.code.strip().upper()
    if payload.discount_type not in {"stars_off", "free_access"}:
        raise HTTPException(status_code=400, detail="discount_type must be stars_off or free_access")
    existing = (await db.execute(select(Coupon).where(Coupon.code == code))).scalar_one_or_none()
    if existing is not None and existing.deleted_at is None:
        raise HTTPException(status_code=409, detail="Coupon code already exists")
    c = Coupon(
        code=code,
        discount_type=payload.discount_type,
        discount_stars=payload.discount_stars,
        product_id=payload.product_id,
        max_uses=payload.max_uses,
        one_per_user=payload.one_per_user,
        expires_at=payload.expires_at,
        is_enabled=payload.is_enabled,
    )
    db.add(c)
    await db.flush()
    await AuditService(db).log(
        action="coupon.created",
        target_type="coupon",
        target_id=str(c.id),
        actor=ctx.user,
        details={"code": c.code, "discount_type": c.discount_type},
    )
    await db.commit()
    return {"id": c.id, "code": c.code, "discount_type": c.discount_type}


@router.post("/coupons/redeem")
async def redeem_coupon(
    payload: CouponRedeemIn,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        res = await CouponService(db).validate_and_redeem(
            code=payload.code,
            telegram_user_id=payload.telegram_user_id,
            price_stars=payload.price_stars,
            product_id=payload.product_id,
            order_ref=payload.order_ref,
            dry_run=payload.dry_run,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not payload.dry_run:
        await db.commit()
    return res


@router.delete("/coupons/{coupon_id}")
async def delete_coupon(
    coupon_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    c = await db.get(Coupon, coupon_id)
    if c is None or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Coupon not found")
    c.deleted_at = utcnow()
    c.is_enabled = False
    await db.commit()
    return {"deleted": True, "id": c.id}


# ---------- Unified Analytics ----------
@router.get("/analytics/overview")
async def analytics_overview(
    ctx: AuthContext = Depends(require_permission(Permission.OVERVIEW_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await get_advanced_analytics(db)


# ---------- Backups (OWNER-ONLY) ----------
def _get_storage(settings: Settings) -> LocalDiskStorageAdapter:
    return LocalDiskStorageAdapter(settings.local_storage_path)


@router.get("/backups")
async def list_backups(
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(BackupRecord).order_by(BackupRecord.created_at.desc()).limit(100))).scalars().all()
    return [
        {
            "id": b.id,
            "backup_type": b.backup_type,
            "size_bytes": b.size_bytes,
            "sha256": b.sha256,
            "status": b.status,
            "notes": b.notes,
            "created_at": b.created_at,
            "verified_at": b.verified_at,
        }
        for b in rows
    ]


@router.post("/backups", status_code=201)
async def create_backup(
    payload: BackupCreateIn,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    svc = BackupService(db, _get_storage(settings))
    record = await svc.export_json_backup(actor=ctx.user, notes=payload.notes)
    await AuditService(db).log(
        action="backup.created",
        target_type="backup",
        target_id=record.id,
        actor=ctx.user,
        details={"backup_type": record.backup_type, "size_bytes": record.size_bytes, "sha256": record.sha256},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    return {
        "id": record.id,
        "backup_type": record.backup_type,
        "size_bytes": record.size_bytes,
        "sha256": record.sha256,
        "status": record.status,
        "notes": record.notes,
        "created_at": record.created_at,
    }


@router.post("/backups/{backup_id}/verify-restore")
async def verify_and_restore_backup(
    backup_id: str,
    restore_data: bool = Query(default=True),
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    record = await db.get(BackupRecord, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    svc = BackupService(db, _get_storage(settings))
    try:
        result = await svc.verify_and_restore_backup(record, restore_data=restore_data)
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await AuditService(db).log(
        action="backup.verified_restored" if restore_data else "backup.verified",
        target_type="backup",
        target_id=record.id,
        actor=ctx.user,
        details=result["restored"],
    )
    await db.commit()
    return result


@router.get("/backups/{backup_id}/download")
async def download_backup(
    backup_id: str,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> FileResponse:
    record = await db.get(BackupRecord, backup_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    storage = _get_storage(settings)
    if not storage.exists(record.storage_key):
        raise HTTPException(status_code=404, detail="Backup archive missing from storage")
    path = storage._safe_path(record.storage_key)
    return FileResponse(
        path=str(path),
        filename=f"tg-suite-backup-{record.id[:8]}.json",
        media_type="application/json",
    )


# ---------- AI Settings & Policy Guard (OWNER-ONLY) ----------
@router.get("/ai/status")
async def ai_status(
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    svc = AIService(db, settings)
    logs = (await db.execute(select(AIUsageLog).order_by(AIUsageLog.id.desc()).limit(50))).scalars().all()
    return {
        "policy": svc.policy_status(),
        "logs": [
            {
                "id": entry.id,
                "provider": entry.provider,
                "task_type": entry.task_type,
                "prompt_excerpt": entry.prompt_excerpt,
                "citations": entry.citations or [],
                "status": entry.status,
                "error_message": entry.error_message,
                "created_at": entry.created_at,
            }
            for entry in logs
        ],
    }


@router.post("/ai/test")
async def ai_test_prompt(
    payload: AITestIn,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    svc = AIService(db, settings)
    result = await svc.run_assisted_task(task_type=payload.task_type, prompt=payload.prompt)
    await db.commit()
    return result
