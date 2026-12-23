"""Owner settings, audit logs, and diagnostics DTOs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class OwnerSettingsOut(BaseModel):
    owner_telegram_id: int
    owner_display_name: str
    default_timezone: str
    default_language: str
    update_retention_days: int
    notify_new_users: bool
    notify_errors: bool
    notify_payments: bool
    support_terms_text: str
    updated_at: datetime


class OwnerSettingsUpdate(BaseModel):
    owner_display_name: str | None = Field(default=None, min_length=1, max_length=120)
    default_timezone: str | None = Field(default=None, max_length=64)
    default_language: Literal["en", "hi"] | None = None
    update_retention_days: int | None = Field(default=None, ge=1, le=365)
    notify_new_users: bool | None = None
    notify_errors: bool | None = None
    notify_payments: bool | None = None
    support_terms_text: str | None = Field(default=None, max_length=4000)


class ActivityLogOut(BaseModel):
    id: int
    actor_label: str
    actor_telegram_id: int | None
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class OverviewStatsOut(BaseModel):
    total_bots: int
    active_bots: int
    total_users: int
    active_users_7d: int
    new_users_today: int
    blocked_users: int
    banned_users: int
    updates_received_24h: int
    updates_failed_24h: int
    recent_activity: list[ActivityLogOut]
    timezone: str
    notes: list[str]
