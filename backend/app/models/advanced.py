"""Milestone 7 ORM models: Automation Workflows, Nodes, Executions, Referrals, Coupons, Redemptions, and AI Usage Logs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONDict, SoftDeleteMixin, TimestampMixin, utcnow


class AutomationWorkflow(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "automation_workflows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    trigger_type: Mapped[str] = mapped_column(
        String(40), nullable=False, default="start"
    )  # start|keyword|button_click|form_submitted|payment_succeeded|course_enrolled|test_completed|scheduled|admin
    trigger_value: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_steps: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    nodes: Mapped[list[WorkflowNode]] = relationship(
        back_populates="workflow",
        cascade="all, delete-orphan",
        order_by="WorkflowNode.order_index, WorkflowNode.id",
        lazy="selectin",
    )


class WorkflowNode(Base):
    __tablename__ = "workflow_nodes"
    __table_args__ = (UniqueConstraint("workflow_id", "node_key", name="uq_workflow_node_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        ForeignKey("automation_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    node_key: Mapped[str] = mapped_column(String(64), nullable=False)
    node_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # condition|send_message|show_menu|open_form|grant_access|add_tag|notify_owner|create_ticket|delay|fallback
    config: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    next_node_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    fallback_node_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    workflow: Mapped[AutomationWorkflow] = relationship(back_populates="nodes")


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    workflow_id: Mapped[int] = mapped_column(
        ForeignKey("automation_workflows.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    is_dry_run: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="completed")  # completed|loop_stopped|failed
    steps_executed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    trace: Mapped[list[dict[str, Any]]] = mapped_column(JSONDict, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class Referral(Base):
    __tablename__ = "referrals"
    __table_args__ = (UniqueConstraint("bot_id", "invited_user_id", name="uq_bot_invited_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    referral_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    inviter_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    invited_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")  # pending|qualified|rewarded
    reward_note: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class Coupon(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "coupons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    discount_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="stars_off"
    )  # stars_off | free_access
    discount_stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    max_uses: Mapped[int | None] = mapped_column(Integer, nullable=True)
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    one_per_user: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CouponRedemption(Base):
    __tablename__ = "coupon_redemptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    coupon_id: Mapped[int] = mapped_column(
        ForeignKey("coupons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    order_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    discount_applied_stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    redeemed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AIUsageLog(Base):
    __tablename__ = "ai_usage_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider: Mapped[str] = mapped_column(String(48), nullable=False, default="disabled")
    task_type: Mapped[str] = mapped_column(String(48), nullable=False)
    prompt_excerpt: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    citations: Mapped[list[str]] = mapped_column(JSONDict, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="blocked")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
