"""Milestone 3 Support Inbox & Forum Topics service with strict staff isolation."""

from __future__ import annotations

import logging
from typing import Protocol

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.bots import ConnectedBot
from app.models.forms_support import (
    Conversation,
    ConversationMessage,
    InternalNote,
    SupportAssignment,
    SupportTicket,
)
from app.models.system import StaffUser
from app.models.users import TelegramUser, UserTag, UserTagAssignment
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)


class SupportMessenger(Protocol):
    """Pluggable Telegram delivery adapter for Forum Topics mirroring and staff replies."""

    async def create_forum_topic(self, bot: ConnectedBot, chat_id: int, title: str) -> int: ...
    async def send_to_chat(
        self, bot: ConnectedBot, chat_id: int, text: str, thread_id: int | None = None
    ) -> int | None: ...


class SupportService:
    def __init__(self, session: AsyncSession, messenger: SupportMessenger | None = None) -> None:
        self.session = session
        self.audit = AuditService(session)
        self.messenger = messenger

    def assert_ticket_access(self, ticket: SupportTicket, actor: StaffUser) -> None:
        """Mandatory isolation: non-owner staff can only view/reply to tickets assigned to them."""
        if actor.is_owner:
            return
        if ticket.assigned_staff_id != actor.id:
            raise HTTPException(
                status_code=403,
                detail="You do not have access to another agent's or unassigned support ticket.",
            )

    async def get_or_create_conversation_and_ticket(
        self,
        *,
        bot: ConnectedBot,
        telegram_user_id: int,
        user_label: str = "",
    ) -> tuple[Conversation, SupportTicket]:
        conv = (
            await self.session.execute(
                select(Conversation).where(
                    Conversation.bot_id == bot.id,
                    Conversation.telegram_user_id == telegram_user_id,
                )
            )
        ).scalar_one_or_none()
        if conv is None:
            conv = Conversation(
                bot_id=bot.id,
                telegram_user_id=telegram_user_id,
                last_message_at=utcnow(),
            )
            self.session.add(conv)
            await self.session.flush()

        # Ensure Forum Topic is created ONCE per user when configured
        bot_settings = bot.settings
        if (
            self.messenger is not None
            and bot_settings is not None
            and bot_settings.forum_topics_enabled
            and bot_settings.support_group_chat_id
            and conv.forum_topic_id is None
        ):
            try:
                title = f"{user_label or 'User'} ({telegram_user_id})"[:120]
                topic_id = await self.messenger.create_forum_topic(
                    bot, int(bot_settings.support_group_chat_id), title
                )
                conv.forum_group_chat_id = int(bot_settings.support_group_chat_id)
                conv.forum_topic_id = int(topic_id)
            except Exception as exc:
                logger.warning("Forum topic creation failed (falling back to dashboard inbox): %s", exc)

        ticket = (
            await self.session.execute(
                select(SupportTicket).where(SupportTicket.conversation_id == conv.id)
            )
        ).scalar_one_or_none()
        if ticket is None:
            ticket = SupportTicket(
                conversation_id=conv.id,
                bot_id=bot.id,
                telegram_user_id=telegram_user_id,
                status="open",
                subject=f"Conversation with {user_label or telegram_user_id}"[:200],
            )
            self.session.add(ticket)
            await self.session.flush()
        return conv, ticket

    async def record_inbound_message(
        self,
        *,
        bot: ConnectedBot,
        telegram_user_id: int,
        user_label: str,
        text: str,
        message_type: str = "text",
        media_file_id: str | None = None,
        media_group_id: str | None = None,
        telegram_message_id: int | None = None,
    ) -> tuple[Conversation, SupportTicket, ConversationMessage]:
        conv, ticket = await self.get_or_create_conversation_and_ticket(
            bot=bot, telegram_user_id=telegram_user_id, user_label=user_label
        )
        mirrored_id: int | None = None
        if self.messenger and conv.forum_group_chat_id and conv.forum_topic_id:
            try:
                mirrored_id = await self.messenger.send_to_chat(
                    bot,
                    int(conv.forum_group_chat_id),
                    f"<b>{user_label or telegram_user_id}</b>:\n{text or f'[{message_type}]'}",
                    thread_id=int(conv.forum_topic_id),
                )
            except Exception as exc:
                logger.warning("Mirroring inbound message to topic failed: %s", exc)

        msg = ConversationMessage(
            conversation_id=conv.id,
            direction="inbound",
            sender_telegram_id=telegram_user_id,
            message_type=message_type,
            text=text,
            media_file_id=media_file_id,
            media_group_id=media_group_id,
            telegram_message_id=telegram_message_id,
            mirrored_message_id=mirrored_id,
            created_at=utcnow(),
        )
        self.session.add(msg)
        conv.last_message_at = utcnow()
        conv.last_message_preview = (text or f"[{message_type}]")[:250]
        conv.unread_count += 1
        if ticket.status in ("resolved", "closed"):
            ticket.status = "open"
        await self.session.commit()
        return conv, ticket, msg

    async def reply_to_ticket(
        self,
        *,
        ticket: SupportTicket,
        bot: ConnectedBot,
        text: str,
        actor: StaffUser,
    ) -> ConversationMessage:
        self.assert_ticket_access(ticket, actor)
        conv = await self.session.get(Conversation, ticket.conversation_id)
        assert conv is not None

        delivered_msg_id: int | None = None
        if self.messenger is not None:
            delivered_msg_id = await self.messenger.send_to_chat(
                bot, int(ticket.telegram_user_id), text
            )

        msg = ConversationMessage(
            conversation_id=conv.id,
            direction="outbound",
            sender_staff_id=actor.id,
            message_type="text",
            text=text,
            telegram_message_id=delivered_msg_id,
            created_at=utcnow(),
        )
        self.session.add(msg)
        conv.last_message_at = utcnow()
        conv.last_message_preview = f"You: {text}"[:250]
        conv.unread_count = 0
        if ticket.first_response_at is None:
            ticket.first_response_at = utcnow()

        await self.audit.log(
            action="support.replied",
            target_type="support_ticket",
            target_id=str(ticket.id),
            actor=actor,
            details={"telegram_user_id": ticket.telegram_user_id},
        )
        await self.session.commit()
        return msg

    async def update_ticket(
        self,
        ticket: SupportTicket,
        *,
        actor: StaffUser,
        status: str | None = None,
        priority: str | None = None,
        subject: str | None = None,
        assigned_staff_id: int | None = None,
        update_assignment: bool = False,
    ) -> SupportTicket:
        self.assert_ticket_access(ticket, actor)
        if status is not None:
            ticket.status = status
            if status == "resolved":
                ticket.resolved_at = utcnow()
        if priority is not None:
            ticket.priority = priority
        if subject is not None:
            ticket.subject = subject
        if update_assignment:
            if not actor.is_owner:
                raise HTTPException(status_code=403, detail="Only the owner can reassign tickets.")
            ticket.assigned_staff_id = assigned_staff_id
            self.session.add(
                SupportAssignment(
                    ticket_id=ticket.id,
                    staff_user_id=assigned_staff_id,
                    assigned_by_staff_id=actor.id,
                    assigned_at=utcnow(),
                )
            )
        await self.audit.log(
            action="support.ticket_updated",
            target_type="support_ticket",
            target_id=str(ticket.id),
            actor=actor,
            details={"status": ticket.status, "assigned_staff_id": ticket.assigned_staff_id},
        )
        await self.session.commit()
        await self.session.refresh(ticket)
        return ticket

    async def add_internal_note(
        self, ticket: SupportTicket, body: str, actor: StaffUser
    ) -> InternalNote:
        self.assert_ticket_access(ticket, actor)
        note = InternalNote(
            ticket_id=ticket.id,
            author_staff_id=actor.id,
            author_label=actor.display_name,
            body=body.strip(),
            created_at=utcnow(),
        )
        self.session.add(note)
        await self.session.commit()
        await self.session.refresh(note)
        return note

    async def list_tickets_for_actor(
        self, actor: StaffUser, status_filter: str | None = None, search: str | None = None
    ) -> list[tuple[SupportTicket, Conversation, TelegramUser | None]]:
        stmt = (
            select(SupportTicket, Conversation)
            .join(Conversation, Conversation.id == SupportTicket.conversation_id)
            .order_by(Conversation.last_message_at.desc())
        )
        if not actor.is_owner:
            stmt = stmt.where(SupportTicket.assigned_staff_id == actor.id)
        if status_filter:
            stmt = stmt.where(SupportTicket.status == status_filter)
        rows = (await self.session.execute(stmt)).all()

        out: list[tuple[SupportTicket, Conversation, TelegramUser | None]] = []
        q = (search or "").strip().lower()
        for ticket, conv in rows:
            tg_user = (
                await self.session.execute(
                    select(TelegramUser).where(
                        TelegramUser.bot_id == ticket.bot_id,
                        TelegramUser.telegram_user_id == ticket.telegram_user_id,
                    )
                )
            ).scalar_one_or_none()
            if q:
                haystack = f"{ticket.telegram_user_id} {ticket.subject} {conv.last_message_preview} {(tg_user.first_name if tg_user else '')} {(tg_user.username if tg_user else '')}".lower()
                if q not in haystack:
                    continue
            out.append((ticket, conv, tg_user))
        return out

    async def load_user_tags(self, bot_id: int, tg_user_id: int) -> list[str]:
        rows = (
            await self.session.execute(
                select(UserTag.name)
                .join(UserTagAssignment, UserTagAssignment.tag_id == UserTag.id)
                .join(TelegramUser, TelegramUser.id == UserTagAssignment.user_id)
                .where(
                    TelegramUser.bot_id == bot_id,
                    TelegramUser.telegram_user_id == tg_user_id,
                )
            )
        ).all()
        return [str(r[0]) for r in rows]
