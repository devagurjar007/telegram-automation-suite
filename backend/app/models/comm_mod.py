"""Milestone 6 ORM models: Broadcasts, Broadcast Recipients, Scheduled Jobs, Filters, and Moderation Events."""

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
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, JSONDict, SoftDeleteMixin, TimestampMixin, utcnow


class Broadcast(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "broadcasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    media_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    buttons: Mapped[list[dict[str, Any]]] = mapped_column(JSONDict, nullable=False, default=list)
    segment_filters: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    excluded_user_ids: Mapped[list[int]] = mapped_column(JSONDict, nullable=False, default=list)
    messages_per_second: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="draft", index=True
    )  # draft | scheduled | running | paused | cancelled | completed | failed
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_recipients: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sent_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocked_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class BroadcastRecipient(Base):
    __tablename__ = "broadcast_recipients"
    __table_args__ = (
        UniqueConstraint("broadcast_id", "telegram_user_id", name="uq_broadcast_recipient"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    broadcast_id: Mapped[int] = mapped_column(
        ForeignKey("broadcasts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", index=True
    )  # pending | sent | failed | blocked | skipped
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ScheduledJob(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "scheduled_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    job_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="announcement"
    )  # announcement | reminder | test_reminder | broadcast
    target_type: Mapped[str] = mapped_column(String(24), nullable=False, default="segment")
    target_ref: Mapped[str] = mapped_column(String(160), nullable=False, default="all")
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    recurrence: Mapped[str] = mapped_column(
        String(24), nullable=False, default="once"
    )  # once | daily | weekly
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="scheduled", index=True
    )  # scheduled | paused | completed | cancelled


class ModerationFilter(Base, TimestampMixin):
    __tablename__ = "filters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    filter_type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )  # anti_link | anti_flood | media_filter | restricted_words | duplicate_message | script_filter | captcha | force_join
    action: Mapped[str] = mapped_column(
        String(24), nullable=False, default="delete"
    )  # log | warn | delete | mute | ban
    config: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    whitelist_user_ids: Mapped[list[int]] = mapped_column(JSONDict, nullable=False, default=list)
    user_notice: Mapped[str] = mapped_column(
        String(300), nullable=False, default="Your message was blocked by chat moderation rules."
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ModerationEvent(Base):
    __tablename__ = "moderation_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    filter_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    action_taken: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    message_excerpt: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
