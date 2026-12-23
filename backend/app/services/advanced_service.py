"""Milestone 7 Services: Automation Workflows, Referrals, Coupons, Guarded AI, Backups & Unified Analytics."""

from __future__ import annotations

import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db.base import utcnow
from app.models.advanced import (
    AIUsageLog,
    AutomationWorkflow,
    Coupon,
    CouponRedemption,
    Referral,
    WorkflowExecution,
    WorkflowNode,
)
from app.models.bots import ConnectedBot
from app.models.comm_mod import Broadcast, ModerationEvent
from app.models.core_bot import (
    AutoReplyLog,
    Menu,
    MenuClickEvent,
    MenuItem,
    MessageTemplate,
    UserSegment,
)
from app.models.education import Course, Enrolment, Test, TestAttempt, TestResult
from app.models.forms_support import Form, FormSubmission, SupportTicket
from app.models.shop import Order, PaymentRefund, PaymentTransaction, Product
from app.models.system import BackupRecord, OwnerSettings, StaffUser
from app.models.users import TelegramUser, UserTag, UserTagAssignment
from app.storage.adapter import LocalDiskStorageAdapter

ALLOWED_NODE_TYPES: frozenset[str] = frozenset(
    {
        "condition",
        "send_message",
        "show_menu",
        "open_form",
        "grant_access",
        "add_tag",
        "notify_owner",
        "create_ticket",
        "delay",
        "fallback",
    }
)

ALLOWED_TRIGGER_TYPES: frozenset[str] = frozenset(
    {
        "start",
        "keyword",
        "button_click",
        "form_submitted",
        "payment_succeeded",
        "course_enrolled",
        "test_completed",
        "scheduled",
        "admin",
    }
)

FORBIDDEN_AI_ACTIONS: frozenset[str] = frozenset(
    {
        "refund",
        "refund_stars",
        "ban",
        "ban_user",
        "change_price",
        "update_price",
        "grant_paid_access",
        "grant_access",
        "mass_broadcast",
        "send_broadcast",
        "delete_data",
    }
)

FORBIDDEN_AI_KEYWORDS: tuple[str, ...] = (
    "refund",
    "issue refund",
    "ban user",
    "change price",
    "set price",
    "grant paid access",
    "send broadcast",
    "mass broadcast",
)

SECRET_KEY_MARKERS: tuple[str, ...] = (
    "token_encrypted",
    "webhook_secret",
    "password_hash",
    "totp_secret",
    "api_key",
    "bot_token",
    "secret_key",
)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return _ensure_utc(dt).isoformat()  # type: ignore[union-attr]


# ---------- Workflows ----------
class WorkflowService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_nodes(
        self, workflow: AutomationWorkflow, nodes_payload: list[dict[str, Any]]
    ) -> list[WorkflowNode]:
        if len(nodes_payload) > 50:
            raise ValueError("A workflow cannot exceed 50 nodes")
        seen_keys: set[str] = set()
        validated: list[dict[str, Any]] = []
        for idx, raw in enumerate(nodes_payload):
            node_key = str(raw.get("node_key") or f"step_{idx + 1}").strip()[:64]
            if not node_key or node_key in seen_keys:
                raise ValueError(f"Duplicate or empty node_key: {node_key!r}")
            seen_keys.add(node_key)

            node_type = str(raw.get("node_type") or "").strip().lower()
            if node_type not in ALLOWED_NODE_TYPES:
                raise ValueError(
                    f"Unsupported node_type {node_type!r}. Allowed: {sorted(ALLOWED_NODE_TYPES)}"
                )

            cfg = raw.get("config") or {}
            if not isinstance(cfg, dict):
                raise ValueError(f"Node {node_key!r} config must be a JSON object")

            validated.append(
                {
                    "node_key": node_key,
                    "node_type": node_type,
                    "config": cfg,
                    "next_node_key": (
                        str(raw["next_node_key"]).strip()[:64] if raw.get("next_node_key") else None
                    ),
                    "fallback_node_key": (
                        str(raw["fallback_node_key"]).strip()[:64]
                        if raw.get("fallback_node_key")
                        else None
                    ),
                    "order_index": int(raw.get("order_index", idx)),
                }
            )

        existing_nodes = (
            await self.session.execute(
                select(WorkflowNode).where(WorkflowNode.workflow_id == workflow.id)
            )
        ).scalars().all()
        for existing in existing_nodes:
            await self.session.delete(existing)
        await self.session.flush()

        created: list[WorkflowNode] = []
        for item in validated:
            node = WorkflowNode(workflow_id=workflow.id, **item)
            self.session.add(node)
            created.append(node)

        workflow.version += 1
        await self.session.flush()
        return created

    async def _user_has_tag(self, bot_id: int, telegram_user_id: int, tag_slug: str) -> bool:
        stmt = (
            select(UserTagAssignment.id)
            .join(TelegramUser, TelegramUser.id == UserTagAssignment.user_id)
            .join(UserTag, UserTag.id == UserTagAssignment.tag_id)
            .where(
                TelegramUser.bot_id == bot_id,
                TelegramUser.telegram_user_id == telegram_user_id,
                UserTag.slug == tag_slug,
            )
        )
        return (await self.session.execute(stmt)).scalar_one_or_none() is not None

    async def _apply_tag(self, bot_id: int, telegram_user_id: int, tag_slug: str) -> bool:
        user = (
            await self.session.execute(
                select(TelegramUser).where(
                    TelegramUser.bot_id == bot_id,
                    TelegramUser.telegram_user_id == telegram_user_id,
                )
            )
        ).scalar_one_or_none()
        tag = (
            await self.session.execute(select(UserTag).where(UserTag.slug == tag_slug))
        ).scalar_one_or_none()
        if user is None or tag is None:
            return False
        existing = (
            await self.session.execute(
                select(UserTagAssignment).where(
                    UserTagAssignment.user_id == user.id, UserTagAssignment.tag_id == tag.id
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            self.session.add(UserTagAssignment(user_id=user.id, tag_id=tag.id))
            await self.session.flush()
        return True

    async def execute_workflow(
        self,
        workflow: AutomationWorkflow,
        telegram_user_id: int,
        *,
        context: dict[str, Any] | None = None,
        dry_run: bool = True,
    ) -> WorkflowExecution:
        nodes = (
            await self.session.execute(
                select(WorkflowNode)
                .where(WorkflowNode.workflow_id == workflow.id)
                .order_by(WorkflowNode.order_index, WorkflowNode.id)
            )
        ).scalars().all()

        node_map = {n.node_key: n for n in nodes}
        ctx = context or {}
        trace: list[dict[str, Any]] = []
        visited: set[str] = set()
        status = "completed"
        max_steps = max(1, min(int(workflow.max_steps or 20), 100))

        current_key: str | None = nodes[0].node_key if nodes else None
        steps = 0

        while current_key is not None:
            if current_key in visited:
                status = "loop_stopped"
                trace.append(
                    {
                        "step": steps + 1,
                        "node_key": current_key,
                        "result": "stopped",
                        "reason": "Cycle detected: node already visited in this execution",
                    }
                )
                break
            if steps >= max_steps:
                status = "loop_stopped"
                trace.append(
                    {
                        "step": steps + 1,
                        "node_key": current_key,
                        "result": "stopped",
                        "reason": f"max_steps limit ({max_steps}) reached",
                    }
                )
                break

            node = node_map.get(current_key)
            if node is None:
                status = "failed"
                trace.append(
                    {
                        "step": steps + 1,
                        "node_key": current_key,
                        "result": "missing_node",
                        "reason": f"Target node {current_key!r} does not exist",
                    }
                )
                break

            visited.add(current_key)
            steps += 1
            cfg = node.config or {}
            next_key = node.next_node_key
            outcome = "simulated" if dry_run else "executed"
            detail: dict[str, Any] = {}

            if node.node_type == "condition":
                cond_type = str(cfg.get("type", "context_equals"))
                matched = False
                if cond_type == "has_tag":
                    tag_slug = str(cfg.get("tag_slug", "")).strip()
                    matched = await self._user_has_tag(workflow.bot_id, telegram_user_id, tag_slug)
                    detail = {"check": "has_tag", "tag_slug": tag_slug, "matched": matched}
                else:
                    field_name = str(cfg.get("field", ""))
                    expected = cfg.get("equals")
                    matched = str(ctx.get(field_name, "")) == str(expected)
                    detail = {"check": "context_equals", "field": field_name, "matched": matched}
                next_key = node.next_node_key if matched else node.fallback_node_key
                outcome = "branch_true" if matched else "branch_false"
            elif node.node_type == "send_message":
                detail = {"preview": str(cfg.get("text", ""))[:140]}
            elif node.node_type == "show_menu":
                detail = {"menu_slug": str(cfg.get("menu_slug", ""))}
            elif node.node_type == "open_form":
                detail = {"form_slug": str(cfg.get("form_slug", ""))}
            elif node.node_type == "add_tag":
                tag_slug = str(cfg.get("tag_slug", "")).strip()
                detail = {"tag_slug": tag_slug}
                if not dry_run and tag_slug:
                    applied = await self._apply_tag(workflow.bot_id, telegram_user_id, tag_slug)
                    detail["applied"] = applied
            elif node.node_type == "grant_access":
                # Safety: workflow cannot auto-grant paid products without explicit owner flag
                detail = {
                    "target_type": str(cfg.get("target_type", "free_course")),
                    "target_id": cfg.get("target_id"),
                    "paid_bypass_blocked": True,
                }
            elif node.node_type == "delay":
                detail = {"delay_seconds": min(max(int(cfg.get("seconds", 0) or 0), 0), 604800)}
            elif node.node_type == "notify_owner":
                detail = {"summary": str(cfg.get("message", "Workflow alert"))[:140]}
            elif node.node_type == "create_ticket":
                detail = {"subject": str(cfg.get("subject", "Workflow ticket"))[:140]}
            elif node.node_type == "fallback":
                detail = {"message": str(cfg.get("text", ""))[:140]}

            trace.append(
                {
                    "step": steps,
                    "node_key": node.node_key,
                    "node_type": node.node_type,
                    "result": outcome,
                    "detail": detail,
                    "next": next_key,
                }
            )
            current_key = next_key

        execution = WorkflowExecution(
            workflow_id=workflow.id,
            telegram_user_id=telegram_user_id,
            is_dry_run=dry_run,
            status=status,
            steps_executed=steps,
            trace=trace,
        )
        self.session.add(execution)
        await self.session.flush()
        return execution


# ---------- Referrals ----------
class ReferralService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def record_referral(
        self,
        *,
        bot_id: int,
        referral_code: str,
        inviter_user_id: int,
        invited_user_id: int,
        reward_note: str = "",
    ) -> Referral:
        if inviter_user_id == invited_user_id:
            raise ValueError("Self-referral is not allowed")
        code = referral_code.strip()[:64]
        if not code:
            raise ValueError("Referral code is required")

        existing = (
            await self.session.execute(
                select(Referral).where(
                    Referral.bot_id == bot_id,
                    Referral.invited_user_id == invited_user_id,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ValueError("This user has already been attributed to a referral")

        ref = Referral(
            bot_id=bot_id,
            referral_code=code,
            inviter_user_id=inviter_user_id,
            invited_user_id=invited_user_id,
            status="pending",
            reward_note=reward_note.strip()[:255],
        )
        self.session.add(ref)
        await self.session.flush()
        return ref


# ---------- Coupons ----------
class CouponService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def validate_and_redeem(
        self,
        *,
        code: str,
        telegram_user_id: int,
        price_stars: int,
        product_id: int | None = None,
        order_ref: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        normalized = code.strip().upper()
        coupon = (
            await self.session.execute(
                select(Coupon).where(Coupon.code == normalized, Coupon.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if coupon is None:
            raise ValueError("Coupon not found")
        if not coupon.is_enabled:
            raise ValueError("Coupon is disabled")
        now = utcnow()
        exp = _ensure_utc(coupon.expires_at)
        if exp is not None and exp <= now:
            raise ValueError("Coupon has expired")
        if coupon.product_id is not None and product_id != coupon.product_id:
            raise ValueError("Coupon is not valid for this product")
        if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
            raise ValueError("Coupon usage limit reached")

        if coupon.one_per_user:
            prior = (
                await self.session.execute(
                    select(CouponRedemption.id).where(
                        CouponRedemption.coupon_id == coupon.id,
                        CouponRedemption.telegram_user_id == telegram_user_id,
                    )
                )
            ).scalar_one_or_none()
            if prior is not None:
                raise ValueError("Coupon already used by this user")

        base_price = max(0, int(price_stars))
        if coupon.discount_type == "free_access":
            discount = base_price
            final_stars = 0
            is_free_access = True
        else:
            discount = min(base_price, max(0, int(coupon.discount_stars)))
            final_stars = max(0, base_price - discount)
            is_free_access = False

        if not dry_run:
            coupon.used_count += 1
            self.session.add(
                CouponRedemption(
                    coupon_id=coupon.id,
                    telegram_user_id=telegram_user_id,
                    order_ref=order_ref,
                    discount_applied_stars=discount,
                )
            )
            await self.session.flush()

        return {
            "coupon_id": coupon.id,
            "code": coupon.code,
            "discount_type": coupon.discount_type,
            "original_stars": base_price,
            "discount_stars": discount,
            "final_stars": final_stars,
            "free_access": is_free_access,
            "redeemed": not dry_run,
        }


# ---------- Guarded Optional AI Provider ----------
class AIProvider(Protocol):
    name: str

    async def complete(self, prompt: str, context_snippets: list[str]) -> str: ...


class AIService:
    """Optional AI helper strictly disabled until AI_ENABLED=true and AI_API_KEY is set.

    Never executes autonomous refunds, bans, price changes, paid access grants, or mass broadcasts.
    """

    def __init__(self, session: AsyncSession, settings: Settings, provider: AIProvider | None = None) -> None:
        self.session = session
        self.settings = settings
        self.provider = provider

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.ai_enabled and self.settings.ai_api_key.get_secret_value().strip())

    def policy_status(self) -> dict[str, Any]:
        return {
            "enabled": self.settings.ai_enabled,
            "configured": self.is_configured,
            "provider": self.settings.ai_provider or "disabled",
            "api_key_present": bool(self.settings.ai_api_key.get_secret_value().strip()),
            "forbidden_autonomous_actions": sorted(FORBIDDEN_AI_ACTIONS),
        }

    async def _collect_rag_citations(self, query: str) -> tuple[list[str], list[str]]:
        keywords = [w.lower() for w in query.split() if len(w) >= 4][:5]
        citations: list[str] = []
        snippets: list[str] = []
        if not keywords:
            return citations, snippets

        templates = (
            await self.session.execute(
                select(MessageTemplate).where(MessageTemplate.deleted_at.is_(None), MessageTemplate.is_enabled.is_(True))
            )
        ).scalars().all()
        for t in templates:
            hay = f"{t.name} {t.text}".lower()
            if any(k in hay for k in keywords):
                citations.append(f"template:{t.slug}")
                snippets.append(f"[{t.slug}] {t.text[:200]}")
                if len(citations) >= 5:
                    break

        if len(citations) < 5:
            courses = (
                await self.session.execute(
                    select(Course).where(Course.deleted_at.is_(None), Course.status == "published")
                )
            ).scalars().all()
            for c in courses:
                hay = f"{c.title} {c.description}".lower()
                if any(k in hay for k in keywords):
                    citations.append(f"course:{c.slug}")
                    snippets.append(f"[{c.slug}] {c.title}: {c.description[:160]}")
                    if len(citations) >= 5:
                        break
        return citations, snippets

    async def run_assisted_task(self, *, task_type: str, prompt: str) -> dict[str, Any]:
        norm_task = task_type.strip().lower()
        excerpt = prompt.strip()[:255]
        lower_prompt = prompt.lower()

        if norm_task in FORBIDDEN_AI_ACTIONS or any(kw in lower_prompt for kw in FORBIDDEN_AI_KEYWORDS):
            log = AIUsageLog(
                provider=self.settings.ai_provider or "policy_guard",
                task_type=norm_task[:48],
                prompt_excerpt=excerpt,
                citations=[],
                status="blocked",
                error_message=(
                    "Policy guard blocked sensitive autonomous action "
                    "(refunds, bans, price changes, paid access grants, and mass broadcasts require human approval)."
                ),
            )
            self.session.add(log)
            await self.session.flush()
            return {
                "allowed": False,
                "status": "blocked",
                "reason": log.error_message,
                "citations": [],
                "log_id": log.id,
            }

        citations, snippets = await self._collect_rag_citations(prompt)

        if not self.is_configured or self.provider is None:
            log = AIUsageLog(
                provider=self.settings.ai_provider or "disabled",
                task_type=norm_task[:48],
                prompt_excerpt=excerpt,
                citations=citations,
                status="disabled",
                error_message="AI assistant is disabled until AI_ENABLED=true and AI_API_KEY are configured.",
            )
            self.session.add(log)
            await self.session.flush()
            return {
                "allowed": False,
                "status": "disabled",
                "reason": log.error_message,
                "citations": citations,
                "log_id": log.id,
            }

        try:
            text = await self.provider.complete(prompt, snippets)
            log = AIUsageLog(
                provider=self.provider.name[:48],
                task_type=norm_task[:48],
                prompt_excerpt=excerpt,
                citations=citations,
                status="completed",
            )
            self.session.add(log)
            await self.session.flush()
            return {
                "allowed": True,
                "status": "completed",
                "draft_response": text,
                "citations": citations,
                "requires_owner_review": True,
                "log_id": log.id,
            }
        except Exception as exc:
            log = AIUsageLog(
                provider=self.settings.ai_provider or "error",
                task_type=norm_task[:48],
                prompt_excerpt=excerpt,
                citations=citations,
                status="failed",
                error_message=str(exc)[:500],
            )
            self.session.add(log)
            await self.session.flush()
            return {
                "allowed": False,
                "status": "failed",
                "reason": "AI provider call failed",
                "citations": citations,
                "log_id": log.id,
            }


# ---------- Backup & Restore ----------
class BackupService:
    """Exports and verifies secret-free JSON configuration backups with SHA-256 checksums."""

    def __init__(self, session: AsyncSession, storage: LocalDiskStorageAdapter) -> None:
        self.session = session
        self.storage = storage

    async def export_json_backup(self, *, actor: StaffUser | None, notes: str = "") -> BackupRecord:
        settings_row = await self.session.get(OwnerSettings, 1)
        bots = (
            await self.session.execute(
                select(ConnectedBot).where(ConnectedBot.deleted_at.is_(None)).order_by(ConnectedBot.id)
            )
        ).scalars().all()
        tags = (await self.session.execute(select(UserTag).order_by(UserTag.id))).scalars().all()
        templates = (
            await self.session.execute(
                select(MessageTemplate).where(MessageTemplate.deleted_at.is_(None)).order_by(MessageTemplate.id)
            )
        ).scalars().all()
        segments = (
            await self.session.execute(
                select(UserSegment).where(UserSegment.deleted_at.is_(None)).order_by(UserSegment.id)
            )
        ).scalars().all()
        menus = (
            await self.session.execute(select(Menu).where(Menu.deleted_at.is_(None)).order_by(Menu.id))
        ).scalars().all()
        menu_items = (await self.session.execute(select(MenuItem).order_by(MenuItem.id))).scalars().all()
        forms = (
            await self.session.execute(select(Form).where(Form.deleted_at.is_(None)).order_by(Form.id))
        ).scalars().all()
        courses = (
            await self.session.execute(select(Course).where(Course.deleted_at.is_(None)).order_by(Course.id))
        ).scalars().all()
        products = (
            await self.session.execute(select(Product).where(Product.deleted_at.is_(None)).order_by(Product.id))
        ).scalars().all()
        coupons = (
            await self.session.execute(select(Coupon).where(Coupon.deleted_at.is_(None)).order_by(Coupon.id))
        ).scalars().all()
        workflows = (
            await self.session.execute(
                select(AutomationWorkflow)
                .where(AutomationWorkflow.deleted_at.is_(None))
                .order_by(AutomationWorkflow.id)
            )
        ).scalars().all()

        all_wf_nodes = (
            await self.session.execute(
                select(WorkflowNode).order_by(WorkflowNode.workflow_id, WorkflowNode.order_index, WorkflowNode.id)
            )
        ).scalars().all()
        nodes_by_wf: dict[int, list[WorkflowNode]] = {}
        for wn in all_wf_nodes:
            nodes_by_wf.setdefault(wn.workflow_id, []).append(wn)

        payload: dict[str, Any] = {
            "schema_version": "1.0",
            "exported_at": _iso(utcnow()),
            "secrets_included": False,
            "owner_settings": (
                {
                    "owner_display_name": settings_row.owner_display_name,
                    "default_timezone": settings_row.default_timezone,
                    "default_language": settings_row.default_language,
                    "update_retention_days": settings_row.update_retention_days,
                    "notify_new_users": settings_row.notify_new_users,
                    "notify_errors": settings_row.notify_errors,
                    "notify_payments": settings_row.notify_payments,
                    "support_terms_text": settings_row.support_terms_text,
                }
                if settings_row
                else None
            ),
            # STRICTLY masked metadata only — tokens and webhook secrets are NEVER exported
            "connected_bots_metadata": [
                {
                    "public_id": b.public_id,
                    "name": b.name,
                    "role": b.role,
                    "username": b.username,
                    "token_masked": b.token_masked,
                    "mode": b.mode,
                    "is_enabled": b.is_enabled,
                }
                for b in bots
            ],
            "user_tags": [
                {
                    "slug": t.slug,
                    "name": t.name,
                    "color": t.color,
                    "description": t.description,
                }
                for t in tags
            ],
            "message_templates": [
                {
                    "slug": t.slug,
                    "name": t.name,
                    "category": t.category,
                    "language": t.language,
                    "text": t.text,
                    "media_type": t.media_type,
                    "media_url": t.media_url,
                    "buttons": t.buttons or [],
                    "is_enabled": t.is_enabled,
                }
                for t in templates
            ],
            "user_segments": [
                {
                    "slug": s.slug,
                    "name": s.name,
                    "description": s.description,
                    "filters": s.filters or {},
                }
                for s in segments
            ],
            "menus": [
                {
                    "bot_id": m.bot_id,
                    "slug": m.slug,
                    "name": m.name,
                    "title_text": m.title_text,
                    "is_home": m.is_home,
                    "is_enabled": m.is_enabled,
                    "show_back_button": m.show_back_button,
                    "show_home_button": m.show_home_button,
                    "visibility_tag_slugs": m.visibility_tag_slugs or [],
                }
                for m in menus
            ],
            "menu_items_count": len(menu_items),
            "forms": [{"slug": f.slug, "title": f.title, "purpose": f.purpose} for f in forms],
            "courses": [
                {"slug": c.slug, "title": c.title, "price_stars": c.price_stars, "status": c.status}
                for c in courses
            ],
            "products": [
                {"sku": p.sku, "name": p.name, "price_stars": p.price_stars, "status": p.status}
                for p in products
            ],
            "coupons": [
                {
                    "code": c.code,
                    "discount_type": c.discount_type,
                    "discount_stars": c.discount_stars,
                    "max_uses": c.max_uses,
                    "one_per_user": c.one_per_user,
                    "expires_at": _iso(c.expires_at),
                    "is_enabled": c.is_enabled,
                }
                for c in coupons
            ],
            "automation_workflows": [
                {
                    "bot_id": w.bot_id,
                    "name": w.name,
                    "trigger_type": w.trigger_type,
                    "trigger_value": w.trigger_value,
                    "max_steps": w.max_steps,
                    "is_enabled": w.is_enabled,
                    "nodes": [
                        {
                            "node_key": n.node_key,
                            "node_type": n.node_type,
                            "config": n.config or {},
                            "next_node_key": n.next_node_key,
                            "fallback_node_key": n.fallback_node_key,
                            "order_index": n.order_index,
                        }
                        for n in nodes_by_wf.get(w.id, [])
                    ],
                }
                for w in workflows
            ],
        }

        raw_bytes = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        stored = self.storage.save_stream(io.BytesIO(raw_bytes), suffix=".json", max_bytes=100 * 1024 * 1024)
        record = BackupRecord(
            backup_type="json_config",
            storage_key=stored.storage_key,
            size_bytes=stored.size_bytes,
            sha256=stored.sha256,
            status="completed",
            notes=notes.strip()[:500]
            or f"Exported {len(tags)} tags, {len(templates)} templates, {len(segments)} segments, {len(coupons)} coupons",
            created_by_staff_id=actor.id if actor else None,
        )
        self.session.add(record)
        await self.session.flush()
        return record

    def read_and_verify_archive(self, record: BackupRecord) -> dict[str, Any]:
        if not self.storage.exists(record.storage_key):
            raise FileNotFoundError("Backup archive file is missing from storage")
        with self.storage.open_read(record.storage_key) as f:
            raw = f.read()
        actual_sha = hashlib.sha256(raw).hexdigest()
        if actual_sha != record.sha256:
            raise ValueError(f"Checksum mismatch: expected {record.sha256}, got {actual_sha}")
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or data.get("secrets_included") is True:
            raise ValueError("Invalid backup payload structure")
        return data

    async def verify_and_restore_backup(self, record: BackupRecord, *, restore_data: bool = True) -> dict[str, Any]:
        data = self.read_and_verify_archive(record)
        restored: dict[str, int] = {
            "owner_settings": 0,
            "user_tags": 0,
            "message_templates": 0,
            "user_segments": 0,
            "coupons": 0,
        }

        if restore_data:
            s_data = data.get("owner_settings")
            if isinstance(s_data, dict):
                s_row = await self.session.get(OwnerSettings, 1)
                if s_row is not None:
                    for key in (
                        "owner_display_name",
                        "default_timezone",
                        "default_language",
                        "update_retention_days",
                        "notify_new_users",
                        "notify_errors",
                        "notify_payments",
                        "support_terms_text",
                    ):
                        if key in s_data and s_data[key] is not None:
                            setattr(s_row, key, s_data[key])
                    restored["owner_settings"] = 1

            for t in data.get("user_tags", []):
                slug = str(t.get("slug", "")).strip()
                if not slug:
                    continue
                existing_tag = (
                    await self.session.execute(select(UserTag).where(UserTag.slug == slug))
                ).scalar_one_or_none()
                if existing_tag is None:
                    self.session.add(
                        UserTag(
                            slug=slug,
                            name=str(t.get("name", slug)),
                            color=str(t.get("color", "#2563eb")),
                            description=str(t.get("description", "")),
                        )
                    )
                    restored["user_tags"] += 1

            for tmpl in data.get("message_templates", []):
                slug = str(tmpl.get("slug", "")).strip()
                if not slug:
                    continue
                existing_tmpl = (
                    await self.session.execute(select(MessageTemplate).where(MessageTemplate.slug == slug))
                ).scalar_one_or_none()
                if existing_tmpl is None:
                    self.session.add(
                        MessageTemplate(
                            slug=slug,
                            name=str(tmpl.get("name", slug)),
                            category=str(tmpl.get("category", "general")),
                            language=str(tmpl.get("language", "en")),
                            text=str(tmpl.get("text", "")),
                            media_type=tmpl.get("media_type"),
                            media_url=tmpl.get("media_url"),
                            buttons=tmpl.get("buttons") or [],
                            is_enabled=bool(tmpl.get("is_enabled", True)),
                        )
                    )
                    restored["message_templates"] += 1
                elif existing_tmpl.deleted_at is not None:
                    existing_tmpl.deleted_at = None
                    existing_tmpl.text = str(tmpl.get("text", existing_tmpl.text))
                    restored["message_templates"] += 1

            for seg in data.get("user_segments", []):
                slug = str(seg.get("slug", "")).strip()
                if not slug:
                    continue
                existing_seg = (
                    await self.session.execute(select(UserSegment).where(UserSegment.slug == slug))
                ).scalar_one_or_none()
                if existing_seg is None:
                    self.session.add(
                        UserSegment(
                            slug=slug,
                            name=str(seg.get("name", slug)),
                            description=str(seg.get("description", "")),
                            filters=seg.get("filters") or {},
                        )
                    )
                    restored["user_segments"] += 1
                elif existing_seg.deleted_at is not None:
                    existing_seg.deleted_at = None
                    existing_seg.filters = seg.get("filters") or {}
                    restored["user_segments"] += 1

            for c in data.get("coupons", []):
                code = str(c.get("code", "")).strip().upper()
                if not code:
                    continue
                existing_c = (
                    await self.session.execute(select(Coupon).where(Coupon.code == code))
                ).scalar_one_or_none()
                exp_dt = None
                if c.get("expires_at"):
                    try:
                        exp_dt = datetime.fromisoformat(str(c["expires_at"]))
                    except ValueError:
                        exp_dt = None
                if existing_c is None:
                    self.session.add(
                        Coupon(
                            code=code,
                            discount_type=str(c.get("discount_type", "stars_off")),
                            discount_stars=int(c.get("discount_stars", 0)),
                            max_uses=c.get("max_uses"),
                            one_per_user=bool(c.get("one_per_user", True)),
                            expires_at=exp_dt,
                            is_enabled=bool(c.get("is_enabled", True)),
                        )
                    )
                    restored["coupons"] += 1
                elif existing_c.deleted_at is not None:
                    existing_c.deleted_at = None
                    restored["coupons"] += 1

        record.verified_at = utcnow()
        record.status = "verified"
        await self.session.flush()
        return {
            "backup_id": record.id,
            "checksum_valid": True,
            "sha256": record.sha256,
            "verified_at": _iso(record.verified_at),
            "restored": restored,
            "schema_version": data.get("schema_version", "1.0"),
        }


# ---------- Unified Observable Analytics ----------
async def get_advanced_analytics(session: AsyncSession) -> dict[str, Any]:
    s_row = await session.get(OwnerSettings, 1)
    tz_name = s_row.default_timezone if s_row else "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    now_utc = utcnow()
    seven_days_ago = now_utc - timedelta(days=7)

    # Bot & Audience
    users_total = int(
        (await session.execute(select(func.count(TelegramUser.id)).where(TelegramUser.deleted_at.is_(None)))).scalar()
        or 0
    )
    users_active_7d = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.last_seen_at >= seven_days_ago,
                )
            )
        ).scalar()
        or 0
    )
    users_blocked = int(
        (
            await session.execute(
                select(func.count(TelegramUser.id)).where(
                    TelegramUser.deleted_at.is_(None),
                    TelegramUser.is_blocked.is_(True),
                )
            )
        ).scalar()
        or 0
    )
    menu_clicks = int((await session.execute(select(func.count(MenuClickEvent.id)))).scalar() or 0)
    auto_replies = int((await session.execute(select(func.count(AutoReplyLog.id)))).scalar() or 0)
    form_submissions = int((await session.execute(select(func.count(FormSubmission.id)))).scalar() or 0)

    # Education
    courses_total = int(
        (await session.execute(select(func.count(Course.id)).where(Course.deleted_at.is_(None)))).scalar() or 0
    )
    courses_published = int(
        (
            await session.execute(
                select(func.count(Course.id)).where(Course.deleted_at.is_(None), Course.status == "published")
            )
        ).scalar()
        or 0
    )
    enrolments_total = int((await session.execute(select(func.count(Enrolment.id)))).scalar() or 0)
    tests_total = int(
        (await session.execute(select(func.count(Test.id)).where(Test.deleted_at.is_(None)))).scalar() or 0
    )
    attempts_total = int((await session.execute(select(func.count(TestAttempt.id)))).scalar() or 0)
    results = (await session.execute(select(TestResult.score, TestResult.max_score))).all()
    avg_score_pct = 0.0
    valid_pcts = [(float(sc) / float(mx)) * 100.0 for sc, mx in results if mx and float(mx) > 0]
    if valid_pcts:
        avg_score_pct = round(sum(valid_pcts) / len(valid_pcts), 1)

    # Shop & Stars (XTR)
    orders_total = int((await session.execute(select(func.count(Order.id)))).scalar() or 0)
    orders_paid = int(
        (await session.execute(select(func.count(Order.id)).where(Order.payment_status == "paid"))).scalar() or 0
    )
    gross_stars = int((await session.execute(select(func.coalesce(func.sum(PaymentTransaction.amount_stars), 0)))).scalar() or 0)
    refunded_stars = int((await session.execute(select(func.coalesce(func.sum(PaymentRefund.amount_stars), 0)))).scalar() or 0)

    # Support
    ticket_counts: dict[str, int] = {"open": 0, "pending": 0, "resolved": 0, "closed": 0, "spam": 0}
    for st, cnt in (
        await session.execute(select(SupportTicket.status, func.count(SupportTicket.id)).group_by(SupportTicket.status))
    ).all():
        ticket_counts[str(st)] = int(cnt)

    # Broadcasts & Moderation
    bc_totals = (
        await session.execute(
            select(
                func.count(Broadcast.id),
                func.coalesce(func.sum(Broadcast.sent_count), 0),
                func.coalesce(func.sum(Broadcast.blocked_count), 0),
                func.coalesce(func.sum(Broadcast.failed_count), 0),
            ).where(Broadcast.deleted_at.is_(None))
        )
    ).one()
    moderation_events = int((await session.execute(select(func.count(ModerationEvent.id)))).scalar() or 0)

    # Automation & Growth
    workflows_total = int(
        (
            await session.execute(
                select(func.count(AutomationWorkflow.id)).where(AutomationWorkflow.deleted_at.is_(None))
            )
        ).scalar()
        or 0
    )
    workflows_enabled = int(
        (
            await session.execute(
                select(func.count(AutomationWorkflow.id)).where(
                    AutomationWorkflow.deleted_at.is_(None), AutomationWorkflow.is_enabled.is_(True)
                )
            )
        ).scalar()
        or 0
    )
    workflow_executions = int((await session.execute(select(func.count(WorkflowExecution.id)))).scalar() or 0)
    referrals_total = int((await session.execute(select(func.count(Referral.id)))).scalar() or 0)
    coupon_redemptions = int((await session.execute(select(func.count(CouponRedemption.id)))).scalar() or 0)

    return {
        "timezone": tz_name,
        "generated_at_local": now_utc.astimezone(tz).isoformat(),
        "observable_only": True,
        "bot": {
            "users_total": users_total,
            "users_active_7d": users_active_7d,
            "users_blocked": users_blocked,
            "menu_clicks": menu_clicks,
            "auto_replies": auto_replies,
            "form_submissions": form_submissions,
        },
        "education": {
            "courses_total": courses_total,
            "courses_published": courses_published,
            "enrolments_total": enrolments_total,
            "tests_total": tests_total,
            "attempts_total": attempts_total,
            "avg_score_pct": avg_score_pct,
        },
        "stars": {
            "currency": "XTR",
            "orders_total": orders_total,
            "orders_paid": orders_paid,
            "gross_stars": gross_stars,
            "refunded_stars": refunded_stars,
            "net_stars": max(0, gross_stars - refunded_stars),
        },
        "support": ticket_counts,
        "communication": {
            "broadcasts_total": int(bc_totals[0] or 0),
            "messages_sent": int(bc_totals[1] or 0),
            "users_blocked_during_send": int(bc_totals[2] or 0),
            "messages_failed": int(bc_totals[3] or 0),
            "moderation_events": moderation_events,
        },
        "automation": {
            "workflows_total": workflows_total,
            "workflows_enabled": workflows_enabled,
            "workflow_executions": workflow_executions,
            "referrals_total": referrals_total,
            "coupon_redemptions": coupon_redemptions,
        },
    }
