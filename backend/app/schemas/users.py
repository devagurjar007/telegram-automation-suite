"""Telegram end-user / student and tag DTOs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TagOut(BaseModel):
    id: int
    slug: str
    name: str
    color: str
    description: str


class TagCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    color: str = Field(default="#2563eb", pattern=r"^#[0-9a-fA-F]{6}$")
    description: str = Field(default="", max_length=255)


class UserProfileOut(BaseModel):
    email: str | None
    phone: str | None
    exam_target: str | None
    batch_label: str | None
    internal_notes: str


class UserUpdateRequest(BaseModel):
    email: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    exam_target: str | None = Field(default=None, max_length=120)
    batch_label: str | None = Field(default=None, max_length=120)
    internal_notes: str | None = Field(default=None, max_length=4000)


class UserBanRequest(BaseModel):
    banned: bool
    reason: str = Field(default="", max_length=500)


class TelegramUserOut(BaseModel):
    id: int
    bot_id: int
    telegram_user_id: int
    username: str | None
    first_name: str
    last_name: str
    language_code: str | None
    is_premium: bool
    is_blocked: bool
    is_banned: bool
    ban_reason: str | None
    start_param: str | None
    message_count: int
    first_seen_at: datetime
    last_seen_at: datetime
    tags: list[TagOut]
    profile: UserProfileOut | None
