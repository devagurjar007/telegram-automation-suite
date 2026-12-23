"""Milestone 3 ORM models: Forms, Form Submissions/Answers, Support Conversations, Tickets, Assignments, and Internal Notes."""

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


# ---------- Form Builder ----------
class Form(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "forms"
    __table_args__ = (UniqueConstraint("bot_id", "slug", name="uq_bot_form_slug"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slug: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    purpose: Mapped[str] = mapped_column(
        String(40), nullable=False, default="registration"
    )  # registration | enquiry | feedback | support | scholarship | test_registration
    start_message: Mapped[str] = mapped_column(
        Text, nullable=False, default="Please answer the following questions. Send /cancel anytime to stop."
    )
    completion_message: Mapped[str] = mapped_column(
        Text, nullable=False, default="Thank you! Your response has been submitted."
    )
    allow_duplicates: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    require_consent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    consent_text: Mapped[str] = mapped_column(
        Text, nullable=False, default="I agree to share this information for the stated purpose."
    )
    auto_tag_slug: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notify_owner: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    fields: Mapped[list[FormField]] = relationship(
        back_populates="form",
        cascade="all, delete-orphan",
        order_by="FormField.step_index, FormField.order_index, FormField.id",
        lazy="selectin",
    )


class FormField(Base, TimestampMixin):
    __tablename__ = "form_fields"
    __table_args__ = (UniqueConstraint("form_id", "field_key", name="uq_form_field_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    form_id: Mapped[int] = mapped_column(
        ForeignKey("forms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    placeholder: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    field_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="short_text"
    )  # short_text|long_text|number|email|phone|date|single_choice|multi_choice|file_upload|consent
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    options: Mapped[list[str]] = mapped_column(JSONDict, nullable=False, default=list)
    validation: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    condition_field_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    condition_equals: Mapped[str | None] = mapped_column(String(200), nullable=True)

    form: Mapped[Form] = relationship(back_populates="fields")


class FormSubmission(Base, TimestampMixin):
    __tablename__ = "form_submissions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    form_id: Mapped[int] = mapped_column(
        ForeignKey("forms.id", ondelete="CASCADE"), nullable=False, index=True
    )
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="submitted", index=True
    )  # in_progress | submitted | approved | rejected
    consent_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    current_field_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviewer_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reviewed_by_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    answers: Mapped[list[FormAnswer]] = relationship(
        back_populates="submission",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class FormAnswer(Base):
    __tablename__ = "form_answers"
    __table_args__ = (
        UniqueConstraint("submission_id", "field_key", name="uq_submission_field_answer"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("form_submissions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    value_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    file_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    answered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )

    submission: Mapped[FormSubmission] = relationship(back_populates="answers")


# ---------- Support Inbox & Forum Topics ----------
class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("bot_id", "telegram_user_id", name="uq_bot_user_conversation"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    forum_group_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    forum_topic_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    last_message_preview: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    unread_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    messages: Mapped[list[ConversationMessage]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ConversationMessage.created_at, ConversationMessage.id",
        lazy="selectin",
    )


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # inbound | outbound
    sender_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    sender_telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    message_type: Mapped[str] = mapped_column(
        String(24), nullable=False, default="text"
    )  # text|photo|video|document|audio|voice|sticker|album
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    media_file_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    media_group_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mirrored_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reply_to_message_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class SupportTicket(Base, TimestampMixin):
    __tablename__ = "support_tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="open", index=True
    )  # open | pending | resolved | closed | spam
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    subject: Mapped[str] = mapped_column(String(200), nullable=False, default="Support request")
    assigned_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SupportAssignment(Base):
    __tablename__ = "support_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    staff_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_by_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class InternalNote(Base):
    """Private notes visible ONLY to owner/authorized staff — never delivered to Telegram users."""

    __tablename__ = "internal_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        ForeignKey("support_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    author_label: Mapped[str] = mapped_column(String(120), nullable=False, default="staff")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
