"""Pydantic DTOs for Milestone 3: Forms, Student Registrations, and Support Inbox / Forum Topics."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FormFieldType = Literal[
    "short_text",
    "long_text",
    "number",
    "email",
    "phone",
    "date",
    "single_choice",
    "multi_choice",
    "file_upload",
    "consent",
]


class FormFieldInput(BaseModel):
    field_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_]+$")
    label: str = Field(..., min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    placeholder: str = Field(default="", max_length=160)
    field_type: FormFieldType = "short_text"
    is_required: bool = True
    step_index: int = Field(default=0, ge=0, le=50)
    order_index: int = Field(default=0, ge=0, le=200)
    options: list[str] = Field(default_factory=list)
    validation: dict[str, Any] = Field(default_factory=dict)
    condition_field_key: str | None = Field(default=None, max_length=64)
    condition_equals: str | None = Field(default=None, max_length=200)


class FormFieldOut(FormFieldInput):
    id: int


class FormCreateRequest(BaseModel):
    bot_id: int
    title: str = Field(..., min_length=2, max_length=160)
    slug: str | None = Field(default=None, max_length=80)
    description: str = Field(default="", max_length=2000)
    purpose: Literal[
        "registration", "enquiry", "feedback", "support", "scholarship", "test_registration"
    ] = "registration"
    start_message: str = Field(
        default="Please answer the following questions. Send /cancel anytime to stop.",
        max_length=2000,
    )
    completion_message: str = Field(
        default="Thank you! Your response has been submitted.",
        max_length=2000,
    )
    allow_duplicates: bool = True
    require_consent: bool = False
    consent_text: str = Field(
        default="I agree to share this information for the stated purpose.",
        max_length=1000,
    )
    auto_tag_slug: str | None = Field(default=None, max_length=64)
    notify_owner: bool = True
    is_enabled: bool = True
    fields: list[FormFieldInput] = Field(default_factory=list)


class FormUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=160)
    description: str | None = None
    purpose: Literal[
        "registration", "enquiry", "feedback", "support", "scholarship", "test_registration"
    ] | None = None
    start_message: str | None = None
    completion_message: str | None = None
    allow_duplicates: bool | None = None
    require_consent: bool | None = None
    consent_text: str | None = None
    auto_tag_slug: str | None = None
    notify_owner: bool | None = None
    is_enabled: bool | None = None


class FormFieldsReplaceRequest(BaseModel):
    fields: list[FormFieldInput]


class FormOut(BaseModel):
    id: int
    bot_id: int
    slug: str
    title: str
    description: str
    purpose: str
    start_message: str
    completion_message: str
    allow_duplicates: bool
    require_consent: bool
    consent_text: str
    auto_tag_slug: str | None
    notify_owner: bool
    is_enabled: bool
    fields: list[FormFieldOut]
    submission_count: int = 0
    updated_at: datetime


class FormDirectSubmitRequest(BaseModel):
    telegram_user_id: int = Field(..., gt=0)
    answers: dict[str, str]
    consent_accepted: bool = False


class SubmissionReviewRequest(BaseModel):
    status: Literal["submitted", "approved", "rejected"]
    reviewer_notes: str = Field(default="", max_length=2000)


class FormSubmissionOut(BaseModel):
    id: int
    form_id: int
    form_title: str = ""
    bot_id: int
    telegram_user_id: int
    status: str
    consent_accepted: bool
    reviewer_notes: str
    answers: dict[str, str]
    submitted_at: datetime | None
    created_at: datetime


# ---------- Support Inbox ----------
class TicketReplyRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=4096)
    template_id: int | None = None


class TicketUpdateRequest(BaseModel):
    status: Literal["open", "pending", "resolved", "closed", "spam"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    subject: str | None = Field(default=None, max_length=200)
    assigned_staff_id: int | None = None


class InternalNoteCreateRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)


class ConversationMessageOut(BaseModel):
    id: int
    direction: str
    sender_staff_id: int | None
    sender_telegram_id: int | None
    message_type: str
    text: str
    media_file_id: str | None
    telegram_message_id: int | None
    mirrored_message_id: int | None
    created_at: datetime


class InternalNoteOut(BaseModel):
    id: int
    author_label: str
    body: str
    created_at: datetime


class TicketSummaryOut(BaseModel):
    id: int
    conversation_id: int
    bot_id: int
    telegram_user_id: int
    user_display_name: str
    username: str | None
    status: str
    priority: str
    subject: str
    assigned_staff_id: int | None
    forum_topic_id: int | None
    last_message_preview: str
    unread_count: int
    last_message_at: datetime


class TicketDetailOut(BaseModel):
    ticket: TicketSummaryOut
    messages: list[ConversationMessageOut]
    internal_notes: list[InternalNoteOut]
    user_tags: list[str]
    user_first_seen_at: datetime | None
    user_last_seen_at: datetime | None
    user_is_banned: bool
