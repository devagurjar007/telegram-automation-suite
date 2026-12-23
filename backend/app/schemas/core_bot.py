"""Pydantic DTOs for Milestone 2: welcomes, menus, templates, auto-replies, segments, and basic analytics."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ButtonStyle = Literal["default", "primary", "success", "danger"]


class InlineButtonSpec(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    action_type: Literal["url", "callback", "menu", "message"] = "url"
    action_value: str = Field(..., min_length=1, max_length=512)
    row_index: int = Field(default=0, ge=0, le=20)
    style: ButtonStyle = "default"


# ---------- Welcome Messages ----------
class WelcomeCreateRequest(BaseModel):
    bot_id: int
    name: str = Field(..., min_length=2, max_length=120)
    audience: Literal["new", "returning", "registered", "purchaser", "tag", "all"] = "new"
    audience_tag_slug: str | None = Field(default=None, max_length=64)
    language: Literal["en", "hi", "any"] = "en"
    text: str = Field(..., min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = Field(default=None, max_length=512)
    media_file_id: str | None = Field(default=None, max_length=256)
    buttons: list[InlineButtonSpec] = Field(default_factory=list)
    open_menu_id: int | None = None
    confirmation_text: str | None = Field(default=None, max_length=1000)
    is_default: bool = False


class WelcomeUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    audience: Literal["new", "returning", "registered", "purchaser", "tag", "all"] | None = None
    audience_tag_slug: str | None = None
    language: Literal["en", "hi", "any"] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = None
    media_file_id: str | None = None
    buttons: list[InlineButtonSpec] | None = None
    open_menu_id: int | None = None
    confirmation_text: str | None = None
    is_default: bool | None = None
    status: Literal["draft", "published", "disabled"] | None = None


class WelcomeOut(BaseModel):
    id: int
    bot_id: int
    name: str
    audience: str
    audience_tag_slug: str | None
    language: str
    text: str
    media_type: str | None
    media_url: str | None
    media_file_id: str | None
    buttons: list[dict[str, Any]]
    open_menu_id: int | None
    confirmation_text: str | None
    status: str
    version: int
    is_default: bool
    published_at: datetime | None
    updated_at: datetime


class WelcomePreviewRequest(BaseModel):
    text: str
    first_name: str = "अनन्या"
    username: str = "ananya_prep"
    user_id: int = 123456789
    ref: str = "youtube_2027"
    course: str = "GS Foundation"
    batch: str = "Morning Batch"


# ---------- Menus & Menu Items ----------
class MenuItemInput(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    row_index: int = Field(default=0, ge=0, le=30)
    col_index: int = Field(default=0, ge=0, le=8)
    action_type: Literal[
        "menu", "url", "message", "form", "shop", "course", "quiz", "action", "back", "home"
    ] = "message"
    action_value: str = Field(default="", max_length=2000)
    callback_data: str | None = Field(default=None, max_length=64)
    target_menu_id: int | None = None
    style: ButtonStyle = "default"
    icon_custom_emoji_id: str | None = Field(default=None, max_length=32)
    visibility_tag_slugs: list[str] = Field(default_factory=list)
    is_enabled: bool = True


class MenuItemOut(BaseModel):
    id: int
    menu_id: int
    label: str
    row_index: int
    col_index: int
    action_type: str
    action_value: str
    callback_data: str | None
    target_menu_id: int | None
    style: str
    icon_custom_emoji_id: str | None
    visibility_tag_slugs: list[str]
    is_enabled: bool
    click_count: int


class MenuCreateRequest(BaseModel):
    bot_id: int
    name: str = Field(..., min_length=2, max_length=120)
    slug: str | None = Field(default=None, max_length=80)
    title_text: str = Field(default="Choose an option:", min_length=1, max_length=4096)
    parent_menu_id: int | None = None
    is_home: bool = False
    is_enabled: bool = True
    show_back_button: bool = True
    show_home_button: bool = True
    visibility_tag_slugs: list[str] = Field(default_factory=list)


class MenuUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    title_text: str | None = Field(default=None, min_length=1, max_length=4096)
    parent_menu_id: int | None = None
    is_home: bool | None = None
    is_enabled: bool | None = None
    show_back_button: bool | None = None
    show_home_button: bool | None = None
    visibility_tag_slugs: list[str] | None = None


class MenuItemsReplaceRequest(BaseModel):
    items: list[MenuItemInput]


class MenuOut(BaseModel):
    id: int
    bot_id: int
    slug: str
    name: str
    title_text: str
    parent_menu_id: int | None
    is_home: bool
    is_enabled: bool
    show_back_button: bool
    show_home_button: bool
    visibility_tag_slugs: list[str]
    items: list[MenuItemOut]
    validation_issues: list[str] = Field(default_factory=list)
    updated_at: datetime


# ---------- Templates ----------
class TemplateCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    slug: str | None = Field(default=None, max_length=80)
    category: str = Field(default="general", max_length=48)
    language: Literal["en", "hi", "any"] = "en"
    text: str = Field(..., min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = Field(default=None, max_length=512)
    buttons: list[InlineButtonSpec] = Field(default_factory=list)
    is_enabled: bool = True


class TemplateUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, max_length=48)
    language: Literal["en", "hi", "any"] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = None
    buttons: list[InlineButtonSpec] | None = None
    is_enabled: bool | None = None


class TemplateOut(BaseModel):
    id: int
    slug: str
    name: str
    category: str
    language: str
    text: str
    media_type: str | None
    media_url: str | None
    buttons: list[dict[str, Any]]
    is_enabled: bool
    updated_at: datetime


# ---------- Auto-Replies ----------
class AutoReplyCreateRequest(BaseModel):
    bot_id: int
    name: str = Field(..., min_length=2, max_length=120)
    match_type: Literal["exact", "contains", "command", "fallback"] = "contains"
    triggers: list[str] = Field(default_factory=list)
    case_sensitive: bool = False
    priority: int = Field(default=100, ge=1, le=10000)
    required_tag_slug: str | None = Field(default=None, max_length=64)
    language: Literal["en", "hi", "any"] = "any"
    response_text: str = Field(..., min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = Field(default=None, max_length=512)
    buttons: list[InlineButtonSpec] = Field(default_factory=list)
    open_menu_id: int | None = None
    delay_seconds: int = Field(default=0, ge=0, le=300)
    active_from_hhmm: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    active_to_hhmm: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    is_enabled: bool = True


class AutoReplyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    match_type: Literal["exact", "contains", "command", "fallback"] | None = None
    triggers: list[str] | None = None
    case_sensitive: bool | None = None
    priority: int | None = Field(default=None, ge=1, le=10000)
    required_tag_slug: str | None = None
    language: Literal["en", "hi", "any"] | None = None
    response_text: str | None = Field(default=None, min_length=1, max_length=4096)
    media_type: Literal["photo", "video", "document", "animation", "audio"] | None = None
    media_url: str | None = None
    buttons: list[InlineButtonSpec] | None = None
    open_menu_id: int | None = None
    delay_seconds: int | None = Field(default=None, ge=0, le=300)
    active_from_hhmm: str | None = None
    active_to_hhmm: str | None = None
    is_enabled: bool | None = None


class AutoReplyOut(BaseModel):
    id: int
    bot_id: int
    name: str
    match_type: str
    triggers: list[str]
    case_sensitive: bool
    priority: int
    required_tag_slug: str | None
    language: str
    response_text: str
    media_type: str | None
    media_url: str | None
    buttons: list[dict[str, Any]]
    open_menu_id: int | None
    delay_seconds: int
    active_from_hhmm: str | None
    active_to_hhmm: str | None
    is_enabled: bool
    hit_count: int
    updated_at: datetime


class AutoReplyTestRequest(BaseModel):
    bot_id: int
    sample_text: str = Field(..., min_length=1, max_length=1000)
    language: str = "en"
    user_tags: list[str] = Field(default_factory=list)


class AutoReplyLogOut(BaseModel):
    id: int
    bot_id: int
    rule_id: int
    telegram_user_id: int
    matched_text: str
    matched_trigger: str
    created_at: datetime


# ---------- Segments ----------
class SegmentFilters(BaseModel):
    bot_id: int | None = None
    tag_slugs: list[str] = Field(default_factory=list)
    language: Literal["en", "hi", "any"] = "any"
    exclude_blocked: bool = True
    exclude_banned: bool = True
    active_within_days: int | None = Field(default=None, ge=1, le=3650)
    start_param_prefix: str | None = Field(default=None, max_length=64)
    min_messages: int | None = Field(default=None, ge=0, le=1000000)


class SegmentCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    description: str = Field(default="", max_length=255)
    filters: SegmentFilters


class SegmentOut(BaseModel):
    id: int
    slug: str
    name: str
    description: str
    filters: dict[str, Any]
    matching_users: int
    updated_at: datetime


# ---------- Basic Bot Analytics ----------
class BasicAnalyticsOut(BaseModel):
    timezone: str
    total_users: int
    new_users_7d: int
    active_users_7d: int
    blocked_users: int
    updates_received_7d: int
    updates_failed_7d: int
    daily_new_users: list[dict[str, Any]]
    top_menu_buttons: list[dict[str, Any]]
    top_auto_replies: list[dict[str, Any]]
    top_start_params: list[dict[str, Any]]
    notes: list[str]
