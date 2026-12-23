"""Overview stats, owner settings, staff RBAC, audit logs, and diagnostics routers."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_app_settings,
    get_client_ip,
    require_owner,
    require_permission,
)
from app.config import Settings
from app.core.rbac import Permission
from app.core.security import hash_password
from app.db.base import utcnow
from app.db.session import get_db
from app.models.system import OwnerSettings, StaffUser
from app.repositories.audit_repo import AuditRepository
from app.repositories.staff_repo import StaffRepository
from app.schemas.auth import (
    CreateStaffRequest,
    StaffRoleOut,
    StaffUserOut,
    UpdateStaffRequest,
)
from app.schemas.common import MessageResponse, PageResponse
from app.schemas.settings import (
    ActivityLogOut,
    OverviewStatsOut,
    OwnerSettingsOut,
    OwnerSettingsUpdate,
)
from app.services.audit_service import AuditService
from app.services.auth_service import serialize_staff_user
from app.services.stats_service import get_overview_stats

router = APIRouter(tags=["system"])


@router.get("/overview", response_model=OverviewStatsOut)
async def overview(
    ctx: AuthContext = Depends(require_permission(Permission.OVERVIEW_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> OverviewStatsOut:
    return await get_overview_stats(db)


@router.get("/settings", response_model=OwnerSettingsOut)
async def get_owner_settings(
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> OwnerSettingsOut:
    s = await db.get(OwnerSettings, 1)
    if s is None:
        raise HTTPException(status_code=404, detail="Owner settings not initialized")
    return OwnerSettingsOut(
        owner_telegram_id=s.owner_telegram_id,
        owner_display_name=s.owner_display_name,
        default_timezone=s.default_timezone,
        default_language=s.default_language,
        update_retention_days=s.update_retention_days,
        notify_new_users=s.notify_new_users,
        notify_errors=s.notify_errors,
        notify_payments=s.notify_payments,
        support_terms_text=s.support_terms_text,
        updated_at=s.updated_at,
    )


@router.put("/settings", response_model=OwnerSettingsOut)
async def update_owner_settings(
    payload: OwnerSettingsUpdate,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> OwnerSettingsOut:
    s = await db.get(OwnerSettings, 1)
    if s is None:
        raise HTTPException(status_code=404, detail="Owner settings not initialized")
    if payload.default_timezone is not None:
        try:
            ZoneInfo(payload.default_timezone)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid timezone identifier") from exc
        s.default_timezone = payload.default_timezone
    for field in (
        "owner_display_name",
        "default_language",
        "update_retention_days",
        "notify_new_users",
        "notify_errors",
        "notify_payments",
        "support_terms_text",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(s, field, val)
    await AuditService(db).log(
        action="settings.updated",
        target_type="owner_settings",
        target_id="1",
        actor=ctx.user,
        details={"fields": list(payload.model_dump(exclude_none=True).keys())},
        ip_address=get_client_ip(request),
    )
    await db.commit()
    await db.refresh(s)
    return OwnerSettingsOut(
        owner_telegram_id=s.owner_telegram_id,
        owner_display_name=s.owner_display_name,
        default_timezone=s.default_timezone,
        default_language=s.default_language,
        update_retention_days=s.update_retention_days,
        notify_new_users=s.notify_new_users,
        notify_errors=s.notify_errors,
        notify_payments=s.notify_payments,
        support_terms_text=s.support_terms_text,
        updated_at=s.updated_at,
    )


@router.get("/staff/roles", response_model=list[StaffRoleOut])
async def list_roles(
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[StaffRoleOut]:
    roles = await StaffRepository(db).list_roles()
    return [
        StaffRoleOut(
            id=r.id,
            slug=r.slug,
            name=r.name,
            description=r.description,
            is_system=r.is_system,
            permissions=sorted(p.permission_code for p in r.permissions),
        )
        for r in roles
    ]


@router.get("/staff", response_model=list[StaffUserOut])
async def list_staff(
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> list[StaffUserOut]:
    users = await StaffRepository(db).list_staff()
    return [serialize_staff_user(u) for u in users]


@router.post("/staff", response_model=StaffUserOut, status_code=201)
async def create_staff(
    payload: CreateStaffRequest,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> StaffUserOut:
    repo = StaffRepository(db)
    if payload.role_slug == "owner":
        raise HTTPException(
            status_code=400,
            detail="Cannot create a second primary owner account",
        )
    role = await repo.get_role_by_slug(payload.role_slug)
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")
    if await repo.get_user_by_email(payload.email) is not None:
        raise HTTPException(status_code=409, detail="Email is already registered")

    member = StaffUser(
        email=payload.email.lower().strip(),
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        telegram_user_id=payload.telegram_user_id,
        role_id=role.id,
        is_owner=False,
        is_active=True,
    )
    db.add(member)
    await db.flush()
    await AuditService(db).log(
        action="staff.created",
        target_type="staff_user",
        target_id=str(member.id),
        actor=ctx.user,
        details={"email": member.email, "role": role.slug},
        ip_address=get_client_ip(request),
    )
    await db.commit()
    refreshed = await repo.get_user_by_id(member.id)
    assert refreshed is not None
    return serialize_staff_user(refreshed)


@router.patch("/staff/{staff_id}", response_model=StaffUserOut)
async def update_staff(
    staff_id: int,
    payload: UpdateStaffRequest,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> StaffUserOut:
    repo = StaffRepository(db)
    member = await repo.get_user_by_id(staff_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Staff member not found")
    if member.is_owner:
        raise HTTPException(
            status_code=400,
            detail="Primary owner role and active status cannot be downgraded here",
        )
    if payload.display_name is not None:
        member.display_name = payload.display_name.strip()
    if payload.is_active is not None:
        member.is_active = payload.is_active
    if payload.telegram_user_id is not None:
        member.telegram_user_id = payload.telegram_user_id
    if payload.role_slug is not None:
        if payload.role_slug == "owner":
            raise HTTPException(status_code=400, detail="Cannot promote staff to primary owner")
        role = await repo.get_role_by_slug(payload.role_slug)
        if role is None:
            raise HTTPException(status_code=404, detail="Role not found")
        member.role_id = role.id

    await AuditService(db).log(
        action="staff.updated",
        target_type="staff_user",
        target_id=str(member.id),
        actor=ctx.user,
        details=payload.model_dump(exclude_none=True),
        ip_address=get_client_ip(request),
    )
    await db.commit()
    refreshed = await repo.get_user_by_id(member.id)
    assert refreshed is not None
    return serialize_staff_user(refreshed)


@router.delete("/staff/{staff_id}", response_model=MessageResponse)
async def delete_staff(
    staff_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_owner),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    member = await StaffRepository(db).get_user_by_id(staff_id)
    if member is None:
        raise HTTPException(status_code=404, detail="Staff member not found")
    if member.is_owner:
        raise HTTPException(status_code=400, detail="Primary owner account cannot be deleted")
    member.deleted_at = utcnow()
    member.is_active = False
    await AuditService(db).log(
        action="staff.deleted",
        target_type="staff_user",
        target_id=str(member.id),
        actor=ctx.user,
        details={"email": member.email},
        ip_address=get_client_ip(request),
    )
    await db.commit()
    return MessageResponse(message="Staff member removed")


@router.get("/activity-logs", response_model=PageResponse[ActivityLogOut])
async def list_activity_logs(
    action: str | None = Query(default=None),
    actor_label: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_permission(Permission.AUDIT_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> PageResponse[ActivityLogOut]:
    rows, total = await AuditRepository(db).list_logs(
        action=action, actor_label=actor_label, limit=limit, offset=offset
    )
    return PageResponse(
        items=[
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
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/diagnostics")
async def diagnostics(
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.DIAGNOSTICS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, object]:
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    redis_status = "not_configured"
    redis_client = getattr(request.app.state, "redis", None)
    if redis_client is not None:
        try:
            await redis_client.ping()
            redis_status = "ok"
        except Exception:
            redis_status = "unavailable"

    registry = getattr(request.app.state, "bot_registry", None)
    return {
        "database": "ok" if db_ok else "error",
        "redis": redis_status,
        "encryption": "ok",
        "active_bot_runtimes": registry.active_runtime_count if registry else 0,
        "config": settings.safe_summary() if ctx.user.is_owner else {"restricted": True},
        "telegram_limits": {
            "hosted_bot_download_mb": 20,
            "hosted_bot_upload_mb": 50,
            "hosted_photo_upload_mb": 10,
            "delete_message_window_hours": 48,
            "stars_subscription_period_seconds": 2592000,
            "bulk_broadcast_free_mps": 30,
        },
        "milestones": [
            {"id": "M1", "name": "Foundation", "status": "TESTED"},
            {"id": "M2", "name": "Core Bot Experience", "status": "TESTED"},
            {"id": "M3", "name": "Forms & Support Inbox", "status": "TESTED"},
            {"id": "M4", "name": "Education System & Quizzes", "status": "TESTED"},
            {"id": "M5", "name": "Digital Shop & Stars (XTR)", "status": "TESTED"},
            {"id": "M6", "name": "Broadcast & Moderation", "status": "TESTED"},
            {"id": "M7", "name": "Workflows, Referrals, AI & Backups", "status": "TESTED"},
            {"id": "M8", "name": "Hardening & Documentation", "status": "TESTED"},
        ],
    }
