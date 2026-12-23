"""Connected bots registry, per-bot settings, and idempotent Telegram update log."""

from __future__ import annotations

import uuid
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


class ConnectedBot(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "connected_bots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    public_id: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, index=True, default=lambda: str(uuid.uuid4())
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="working")  # control | working
    telegram_bot_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    username: Mapped[str | None] = mapped_column(String(100), nullable=True, index=True)
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    token_masked: Mapped[str] = mapped_column(String(64), nullable=False)
    webhook_secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    webhook_secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False, default="polling")  # polling | webhook
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="inactive")  # active|inactive|error
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_update_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    settings: Mapped[BotSettings] = relationship(
        back_populates="bot",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class BotSettings(Base, TimestampMixin):
    __tablename__ = "bot_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    short_description: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    default_language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    welcome_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    welcome_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Welcome {first_name}! Use /help to explore commands or /support to reach us.",
    )
    support_group_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    forum_topics_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    command_overrides: Mapped[dict[str, str]] = mapped_column(JSONDict, nullable=False, default=dict)
    protect_content_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    bot: Mapped[ConnectedBot] = relationship(back_populates="settings")


class TelegramUpdate(Base):
    """Durable idempotent record of received Telegram Bot API updates."""

    __tablename__ = "telegram_updates"
    __table_args__ = (
        UniqueConstraint("bot_id", "update_id", name="uq_bot_telegram_update"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    update_type: Mapped[str] = mapped_column(String(48), nullable=False, default="unknown")
    telegram_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="received", index=True
    )  # received | processed | failed | ignored
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
