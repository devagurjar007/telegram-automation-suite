"""Connected bots & bot settings DTOs. NEVER expose raw bot tokens or secrets."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class BotSettingsOut(BaseModel):
    display_name: str
    short_description: str
    default_language: str
    welcome_enabled: bool
    welcome_text: str
    support_group_chat_id: int | None
    forum_topics_enabled: bool
    command_overrides: dict[str, str]
    protect_content_default: bool


class BotSettingsUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)
    short_description: str | None = Field(default=None, max_length=160)
    default_language: Literal["en", "hi"] | None = None
    welcome_enabled: bool | None = None
    welcome_text: str | None = Field(default=None, max_length=4096)
    support_group_chat_id: int | None = None
    forum_topics_enabled: bool | None = None
    command_overrides: dict[str, str] | None = None
    protect_content_default: bool | None = None


class BotCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    role: Literal["control", "working"] = "working"
    bot_token: str = Field(..., min_length=20, max_length=200)
    mode: Literal["polling", "webhook"] = "polling"
    verify_with_telegram: bool = True


class BotRotateTokenRequest(BaseModel):
    bot_token: str = Field(..., min_length=20, max_length=200)
    verify_with_telegram: bool = True


class BotUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    mode: Literal["polling", "webhook"] | None = None
    is_enabled: bool | None = None


class BotOut(BaseModel):
    id: int
    public_id: str
    name: str
    role: str
    telegram_bot_id: int | None
    username: str | None
    token_masked: str
    has_token: bool = True
    mode: str
    status: str
    is_enabled: bool
    webhook_path: str
    last_verified_at: datetime | None
    last_update_at: datetime | None
    last_error: str | None
    settings: BotSettingsOut | None
    created_at: datetime
