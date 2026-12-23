"""Milestone 2 core bot experience schema.

Revision ID: 0002_m2_core_bot
Revises: 0001_m1_foundation
Create Date: 2026-12-23
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_m2_core_bot"
down_revision: str | None = "0001_m1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    op.create_table(
        "menus",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.Integer(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("title_text", sa.Text(), nullable=False),
        sa.Column("parent_menu_id", sa.Integer(), nullable=True),
        sa.Column("is_home", sa.Boolean(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("show_back_button", sa.Boolean(), nullable=False),
        sa.Column("show_home_button", sa.Boolean(), nullable=False),
        sa.Column("visibility_tag_slugs", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["bot_id"], ["connected_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_menu_id"], ["menus.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "slug", name="uq_bot_menu_slug"),
    )
    op.create_index("ix_menus_bot_id", "menus", ["bot_id"])
    op.create_index("ix_menus_slug", "menus", ["slug"])
    op.create_index("ix_menus_deleted_at", "menus", ["deleted_at"])

    op.create_table(
        "menu_items",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("menu_id", sa.Integer(), nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("col_index", sa.Integer(), nullable=False),
        sa.Column("action_type", sa.String(length=32), nullable=False),
        sa.Column("action_value", sa.Text(), nullable=False),
        sa.Column("callback_data", sa.String(length=64), nullable=True),
        sa.Column("target_menu_id", sa.Integer(), nullable=True),
        sa.Column("style", sa.String(length=16), nullable=False),
        sa.Column("icon_custom_emoji_id", sa.String(length=32), nullable=True),
        sa.Column("visibility_tag_slugs", JSON_TYPE, nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("click_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["menu_id"], ["menus.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["target_menu_id"], ["menus.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("menu_id", "callback_data", name="uq_menu_item_callback"),
    )
    op.create_index("ix_menu_items_menu_id", "menu_items", ["menu_id"])

    op.create_table(
        "menu_click_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.Integer(), nullable=False),
        sa.Column("menu_id", sa.Integer(), nullable=False),
        sa.Column("menu_item_id", sa.Integer(), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("clicked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bot_id"], ["connected_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["menu_id"], ["menus.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["menu_item_id"], ["menu_items.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_menu_click_events_bot_id", "menu_click_events", ["bot_id"])
    op.create_index("ix_menu_click_events_clicked_at", "menu_click_events", ["clicked_at"])
    op.create_index("ix_menu_click_events_menu_item_id", "menu_click_events", ["menu_item_id"])

    op.create_table(
        "welcome_messages",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("audience", sa.String(length=32), nullable=False),
        sa.Column("audience_tag_slug", sa.String(length=64), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(length=24), nullable=True),
        sa.Column("media_url", sa.String(length=512), nullable=True),
        sa.Column("media_file_id", sa.String(length=256), nullable=True),
        sa.Column("buttons", JSON_TYPE, nullable=False),
        sa.Column("open_menu_id", sa.Integer(), nullable=True),
        sa.Column("confirmation_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["bot_id"], ["connected_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["open_menu_id"], ["menus.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_welcome_messages_bot_id", "welcome_messages", ["bot_id"])
    op.create_index("ix_welcome_messages_status", "welcome_messages", ["status"])
    op.create_index("ix_welcome_messages_deleted_at", "welcome_messages", ["deleted_at"])

    op.create_table(
        "message_templates",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(length=24), nullable=True),
        sa.Column("media_url", sa.String(length=512), nullable=True),
        sa.Column("buttons", JSON_TYPE, nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_message_template_slug"),
    )
    op.create_index("ix_message_templates_slug", "message_templates", ["slug"])
    op.create_index("ix_message_templates_deleted_at", "message_templates", ["deleted_at"])

    op.create_table(
        "auto_reply_rules",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("match_type", sa.String(length=24), nullable=False),
        sa.Column("triggers", JSON_TYPE, nullable=False),
        sa.Column("case_sensitive", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("required_tag_slug", sa.String(length=64), nullable=True),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=False),
        sa.Column("media_type", sa.String(length=24), nullable=True),
        sa.Column("media_url", sa.String(length=512), nullable=True),
        sa.Column("buttons", JSON_TYPE, nullable=False),
        sa.Column("open_menu_id", sa.Integer(), nullable=True),
        sa.Column("delay_seconds", sa.Integer(), nullable=False),
        sa.Column("active_from_hhmm", sa.String(length=5), nullable=True),
        sa.Column("active_to_hhmm", sa.String(length=5), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("hit_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["bot_id"], ["connected_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["open_menu_id"], ["menus.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_auto_reply_rules_bot_id", "auto_reply_rules", ["bot_id"])
    op.create_index("ix_auto_reply_rules_priority", "auto_reply_rules", ["priority"])
    op.create_index("ix_auto_reply_rules_deleted_at", "auto_reply_rules", ["deleted_at"])

    op.create_table(
        "auto_reply_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.Integer(), nullable=False),
        sa.Column("rule_id", sa.Integer(), nullable=False),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("matched_text", sa.String(length=500), nullable=False),
        sa.Column("matched_trigger", sa.String(length=200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bot_id"], ["connected_bots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rule_id"], ["auto_reply_rules.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_auto_reply_logs_bot_id", "auto_reply_logs", ["bot_id"])
    op.create_index("ix_auto_reply_logs_rule_id", "auto_reply_logs", ["rule_id"])
    op.create_index("ix_auto_reply_logs_created_at", "auto_reply_logs", ["created_at"])

    op.create_table(
        "user_segments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("filters", JSON_TYPE, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_user_segment_slug"),
    )
    op.create_index("ix_user_segments_slug", "user_segments", ["slug"])
    op.create_index("ix_user_segments_deleted_at", "user_segments", ["deleted_at"])


def downgrade() -> None:
    for table in [
        "user_segments",
        "auto_reply_logs",
        "auto_reply_rules",
        "message_templates",
        "welcome_messages",
        "menu_click_events",
        "menu_items",
        "menus",
    ]:
        op.drop_table(table)
