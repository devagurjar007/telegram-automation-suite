"""Milestone 2 ORM models: welcome_messages, menus, menu_items, menu_click_events, message_templates, auto_reply_rules, auto_reply_logs, user_segments."""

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


class WelcomeMessage(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "welcome_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    audience: Mapped[str] = mapped_column(
        String(32), nullable=False, default="new"
    )  # new | returning | registered | purchaser | tag | all
    audience_tag_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")  # en | hi | any
    text: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(24), nullable=True)  # photo|video|document|animation|audio
    media_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    media_file_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    buttons: Mapped[list[dict[str, Any]]] = mapped_column(JSONDict, nullable=False, default=list)
    open_menu_id: Mapped[int | None] = mapped_column(
        ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    confirmation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="draft", index=True
    )  # draft | published | disabled
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Menu(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "menus"
    __table_args__ = (UniqueConstraint("bot_id", "slug", name="uq_bot_menu_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    title_text: Mapped[str] = mapped_column(Text, nullable=False, default="Choose an option:")
    parent_menu_id: Mapped[int | None] = mapped_column(
        ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    is_home: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    show_back_button: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    show_home_button: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    visibility_tag_slugs: Mapped[list[str]] = mapped_column(JSONDict, nullable=False, default=list)

    items: Mapped[list[MenuItem]] = relationship(
        back_populates="menu",
        cascade="all, delete-orphan",
        order_by="MenuItem.row_index, MenuItem.col_index, MenuItem.id",
        foreign_keys="MenuItem.menu_id",
        lazy="selectin",
    )


class MenuItem(Base, TimestampMixin):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint("menu_id", "callback_data", name="uq_menu_item_callback"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    menu_id: Mapped[int] = mapped_column(
        ForeignKey("menus.id", ondelete="CASCADE"), nullable=False, index=True
    )
    label: Mapped[str] = mapped_column(String(120), nullable=False)
    row_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    col_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    action_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="message"
    )  # menu | url | message | form | shop | course | quiz | action | back | home
    action_value: Mapped[str] = mapped_column(Text, nullable=False, default="")
    callback_data: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_menu_id: Mapped[int | None] = mapped_column(
        ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    # Bot API 9.4 official preset styles: default | primary | success | danger
    style: Mapped[str] = mapped_column(String(16), nullable=False, default="default")
    icon_custom_emoji_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    visibility_tag_slugs: Mapped[list[str]] = mapped_column(JSONDict, nullable=False, default=list)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    click_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    menu: Mapped[Menu] = relationship(back_populates="items", foreign_keys=[menu_id])


class MenuClickEvent(Base):
    __tablename__ = "menu_click_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    menu_id: Mapped[int] = mapped_column(
        ForeignKey("menus.id", ondelete="CASCADE"), nullable=False, index=True
    )
    menu_item_id: Mapped[int] = mapped_column(
        ForeignKey("menu_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    clicked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class MessageTemplate(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "message_templates"
    __table_args__ = (UniqueConstraint("slug", name="uq_message_template_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="general")
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    text: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    media_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    buttons: Mapped[list[dict[str, Any]]] = mapped_column(JSONDict, nullable=False, default=list)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AutoReplyRule(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "auto_reply_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    match_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="contains"
    )  # exact | contains | command | fallback
    triggers: Mapped[list[str]] = mapped_column(JSONDict, nullable=False, default=list)
    case_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100, index=True)
    required_tag_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="any")
    response_text: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str | None] = mapped_column(String(24), nullable=True)
    media_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    buttons: Mapped[list[dict[str, Any]]] = mapped_column(JSONDict, nullable=False, default=list)
    open_menu_id: Mapped[int | None] = mapped_column(
        ForeignKey("menus.id", ondelete="SET NULL"), nullable=True
    )
    delay_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active_from_hhmm: Mapped[str | None] = mapped_column(String(5), nullable=True)  # e.g. "09:00"
    active_to_hhmm: Mapped[str | None] = mapped_column(String(5), nullable=True)  # e.g. "21:00"
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    hit_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class AutoReplyLog(Base):
    __tablename__ = "auto_reply_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rule_id: Mapped[int] = mapped_column(
        ForeignKey("auto_reply_rules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    matched_text: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    matched_trigger: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class UserSegment(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "user_segments"
    __table_args__ = (UniqueConstraint("slug", name="uq_user_segment_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    filters: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
