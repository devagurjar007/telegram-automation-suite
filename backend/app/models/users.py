"""Telegram end-users / students, profiles, preferences, and tags ORM models."""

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


class TelegramUser(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "telegram_users"
    __table_args__ = (
        UniqueConstraint("bot_id", "telegram_user_id", name="uq_bot_telegram_user"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    username: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    last_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    language_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    is_bot_account: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_premium: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    is_banned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    ban_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    start_param: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    profile: Mapped[UserProfile | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )
    preferences: Mapped[UserPreferences | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", lazy="selectin"
    )
    tag_assignments: Mapped[list[UserTagAssignment]] = relationship(
        back_populates="user", cascade="all, delete-orphan", lazy="selectin"
    )


class UserProfile(Base, TimestampMixin):
    __tablename__ = "user_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    exam_target: Mapped[str | None] = mapped_column(String(120), nullable=True)
    batch_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    internal_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)

    user: Mapped[TelegramUser] = relationship(back_populates="profile")


class UserPreferences(Base, TimestampMixin):
    __tablename__ = "user_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    preferred_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Asia/Kolkata")
    broadcast_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    reminders_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    user: Mapped[TelegramUser] = relationship(back_populates="preferences")


class UserTag(Base, TimestampMixin):
    __tablename__ = "user_tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#2563eb")
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class UserTagAssignment(Base):
    __tablename__ = "user_tag_assignments"
    __table_args__ = (UniqueConstraint("user_id", "tag_id", name="uq_user_tag_assignment"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("telegram_users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    tag_id: Mapped[int] = mapped_column(
        ForeignKey("user_tags.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    user: Mapped[TelegramUser] = relationship(back_populates="tag_assignments")
    tag: Mapped[UserTag] = relationship(lazy="selectin")
