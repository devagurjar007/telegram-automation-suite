"""Milestone 3 REST API routes: Form Builder, Student Registrations, Exports (CSV/XLSX), and Support Inbox."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.rbac import Permission
from app.db.base import utcnow
from app.db.session import get_db
from app.models.bots import ConnectedBot
from app.models.core_bot import MessageTemplate
from app.models.forms_support import (
    Conversation,
    ConversationMessage,
    Form,
    FormSubmission,
    InternalNote,
    SupportTicket,
)
from app.models.users import TelegramUser
from app.schemas.common import MessageResponse
from app.schemas.forms_support import (
    ConversationMessageOut,
    FormCreateRequest,
    FormDirectSubmitRequest,
    FormFieldsReplaceRequest,
    FormOut,
    FormSubmissionOut,
    FormUpdateRequest,
    InternalNoteCreateRequest,
    InternalNoteOut,
    SubmissionReviewRequest,
    TicketDetailOut,
    TicketReplyRequest,
    TicketSummaryOut,
    TicketUpdateRequest,
)
from app.services.form_service import (
    FormService,
    build_submissions_csv,
    build_submissions_xlsx,
    serialize_form,
    serialize_submission,
)
from app.services.support_service import SupportService

router = APIRouter(tags=["forms-support"])


# ---------- Forms ----------
@router.get("/forms", response_model=list[FormOut])
async def list_forms(
    bot_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[FormOut]:
    rows = await FormService(db).list_forms(bot_id)
    return [serialize_form(f, cnt) for f, cnt in rows]


@router.post("/forms", response_model=FormOut, status_code=201)
async def create_form(
    payload: FormCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> FormOut:
    form = await FormService(db).create(payload, ctx.user)
    return serialize_form(form, 0)


@router.patch("/forms/{form_id}", response_model=FormOut)
async def update_form(
    form_id: int,
    payload: FormUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> FormOut:
    svc = FormService(db)
    form = await svc.get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    updated = await svc.update(form, payload, ctx.user)
    return serialize_form(updated)


@router.put("/forms/{form_id}/fields", response_model=FormOut)
async def replace_form_fields(
    form_id: int,
    payload: FormFieldsReplaceRequest,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> FormOut:
    svc = FormService(db)
    form = await svc.get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    updated = await svc.replace_fields(form, payload.fields, ctx.user)
    return serialize_form(updated)


@router.delete("/forms/{form_id}", response_model=MessageResponse)
async def delete_form(
    form_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    form = await FormService(db).get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    form.deleted_at = utcnow()
    form.is_enabled = False
    await db.commit()
    return MessageResponse(message="Form deleted")


@router.post("/forms/{form_id}/submit", response_model=FormSubmissionOut, status_code=201)
async def submit_form_direct(
    form_id: int,
    payload: FormDirectSubmitRequest,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> FormSubmissionOut:
    svc = FormService(db)
    form = await svc.get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    sub = await svc.submit_direct(
        form=form,
        telegram_user_id=payload.telegram_user_id,
        answers=payload.answers,
        consent_accepted=payload.consent_accepted,
    )
    return serialize_submission(sub, form.title)


@router.get("/forms/{form_id}/submissions", response_model=list[FormSubmissionOut])
async def list_submissions(
    form_id: int,
    status: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[FormSubmissionOut]:
    form = await FormService(db).get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    stmt = (
        select(FormSubmission)
        .where(FormSubmission.form_id == form_id, FormSubmission.status != "in_progress")
        .order_by(FormSubmission.id.desc())
    )
    if status:
        stmt = stmt.where(FormSubmission.status == status)
    rows = (await db.execute(stmt)).scalars().all()
    return [serialize_submission(s, form.title) for s in rows]


@router.get("/registrations", response_model=list[FormSubmissionOut])
async def list_all_registrations(
    status: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[FormSubmissionOut]:
    stmt = (
        select(FormSubmission, Form.title)
        .join(Form, Form.id == FormSubmission.form_id)
        .where(FormSubmission.status != "in_progress")
        .order_by(FormSubmission.id.desc())
    )
    if status:
        stmt = stmt.where(FormSubmission.status == status)
    rows = (await db.execute(stmt)).all()
    return [serialize_submission(s, title) for s, title in rows]


@router.patch("/submissions/{submission_id}/review", response_model=FormSubmissionOut)
async def review_submission(
    submission_id: int,
    payload: SubmissionReviewRequest,
    ctx: AuthContext = Depends(require_permission(Permission.FORMS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> FormSubmissionOut:
    sub = await db.get(FormSubmission, submission_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="Submission not found")
    updated = await FormService(db).review_submission(
        sub, status=payload.status, reviewer_notes=payload.reviewer_notes, actor=ctx.user
    )
    form = await db.get(Form, sub.form_id)
    return serialize_submission(updated, form.title if form else "")


@router.get("/forms/{form_id}/export")
async def export_form_submissions(
    form_id: int,
    fmt: str = Query(default="csv", pattern=r"^(csv|xlsx)$"),
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EXPORT.value)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    form = await FormService(db).get_form(form_id)
    if form is None:
        raise HTTPException(status_code=404, detail="Form not found")
    subs = list(
        (
            await db.execute(
                select(FormSubmission)
                .where(FormSubmission.form_id == form_id, FormSubmission.status != "in_progress")
                .order_by(FormSubmission.id.asc())
            )
        ).scalars().all()
    )
    if fmt == "xlsx":
        data = build_submissions_xlsx(form, subs)
        return Response(
            content=data,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{form.slug}-submissions.xlsx"'},
        )
    data = build_submissions_csv(form, subs)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{form.slug}-submissions.csv"'},
    )


# ---------- Support Inbox ----------
@router.get("/inbox/tickets", response_model=list[TicketSummaryOut])
async def list_tickets(
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.INBOX_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[TicketSummaryOut]:
    rows = await SupportService(db).list_tickets_for_actor(ctx.user, status_filter=status, search=search)
    return [
        TicketSummaryOut(
            id=t.id,
            conversation_id=c.id,
            bot_id=t.bot_id,
            telegram_user_id=t.telegram_user_id,
            user_display_name=(
                f"{u.first_name} {u.last_name}".strip() if u else f"User {t.telegram_user_id}"
            ),
            username=u.username if u else None,
            status=t.status,
            priority=t.priority,
            subject=t.subject,
            assigned_staff_id=t.assigned_staff_id,
            forum_topic_id=c.forum_topic_id,
            last_message_preview=c.last_message_preview,
            unread_count=c.unread_count,
            last_message_at=c.last_message_at,
        )
        for t, c, u in rows
    ]


@router.get("/inbox/tickets/{ticket_id}", response_model=TicketDetailOut)
async def get_ticket_detail(
    ticket_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.INBOX_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> TicketDetailOut:
    svc = SupportService(db)
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    svc.assert_ticket_access(ticket, ctx.user)
    conv = await db.get(Conversation, ticket.conversation_id)
    assert conv is not None
    tg_user = (
        await db.execute(
            select(TelegramUser).where(
                TelegramUser.bot_id == ticket.bot_id,
                TelegramUser.telegram_user_id == ticket.telegram_user_id,
            )
        )
    ).scalar_one_or_none()
    msgs = (
        await db.execute(
            select(ConversationMessage)
            .where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.created_at.asc(), ConversationMessage.id.asc())
        )
    ).scalars().all()
    notes = (
        await db.execute(
            select(InternalNote)
            .where(InternalNote.ticket_id == ticket.id)
            .order_by(InternalNote.created_at.asc())
        )
    ).scalars().all()
    tags = await svc.load_user_tags(ticket.bot_id, ticket.telegram_user_id)

    summary = TicketSummaryOut(
        id=ticket.id,
        conversation_id=conv.id,
        bot_id=ticket.bot_id,
        telegram_user_id=ticket.telegram_user_id,
        user_display_name=(
            f"{tg_user.first_name} {tg_user.last_name}".strip()
            if tg_user
            else f"User {ticket.telegram_user_id}"
        ),
        username=tg_user.username if tg_user else None,
        status=ticket.status,
        priority=ticket.priority,
        subject=ticket.subject,
        assigned_staff_id=ticket.assigned_staff_id,
        forum_topic_id=conv.forum_topic_id,
        last_message_preview=conv.last_message_preview,
        unread_count=conv.unread_count,
        last_message_at=conv.last_message_at,
    )
    return TicketDetailOut(
        ticket=summary,
        messages=[
            ConversationMessageOut(
                id=m.id,
                direction=m.direction,
                sender_staff_id=m.sender_staff_id,
                sender_telegram_id=m.sender_telegram_id,
                message_type=m.message_type,
                text=m.text,
                media_file_id=m.media_file_id,
                telegram_message_id=m.telegram_message_id,
                mirrored_message_id=m.mirrored_message_id,
                created_at=m.created_at,
            )
            for m in msgs
        ],
        internal_notes=[
            InternalNoteOut(
                id=n.id, author_label=n.author_label, body=n.body, created_at=n.created_at
            )
            for n in notes
        ],
        user_tags=tags,
        user_first_seen_at=tg_user.first_seen_at if tg_user else None,
        user_last_seen_at=tg_user.last_seen_at if tg_user else None,
        user_is_banned=bool(tg_user.is_banned) if tg_user else False,
    )


@router.post("/inbox/tickets/{ticket_id}/reply", response_model=ConversationMessageOut)
async def reply_ticket(
    ticket_id: int,
    payload: TicketReplyRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.INBOX_REPLY.value)),
    db: AsyncSession = Depends(get_db),
) -> ConversationMessageOut:
    messenger = getattr(request.app.state, "support_messenger", None)
    svc = SupportService(db, messenger=messenger)
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    bot = await db.get(ConnectedBot, ticket.bot_id)
    if bot is None:
        raise HTTPException(status_code=404, detail="Bot not found")

    reply_text = payload.text
    if payload.template_id is not None:
        tpl = await db.get(MessageTemplate, payload.template_id)
        if tpl and tpl.deleted_at is None:
            reply_text = tpl.text

    msg = await svc.reply_to_ticket(ticket=ticket, bot=bot, text=reply_text, actor=ctx.user)
    return ConversationMessageOut(
        id=msg.id,
        direction=msg.direction,
        sender_staff_id=msg.sender_staff_id,
        sender_telegram_id=msg.sender_telegram_id,
        message_type=msg.message_type,
        text=msg.text,
        media_file_id=msg.media_file_id,
        telegram_message_id=msg.telegram_message_id,
        mirrored_message_id=msg.mirrored_message_id,
        created_at=msg.created_at,
    )


@router.patch("/inbox/tickets/{ticket_id}", response_model=MessageResponse)
async def update_ticket(
    ticket_id: int,
    payload: TicketUpdateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.INBOX_REPLY.value)),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    fields_set = payload.model_fields_set
    await SupportService(db).update_ticket(
        ticket,
        actor=ctx.user,
        status=payload.status,
        priority=payload.priority,
        subject=payload.subject,
        assigned_staff_id=payload.assigned_staff_id,
        update_assignment="assigned_staff_id" in fields_set,
    )
    return MessageResponse(message="Ticket updated")


@router.post("/inbox/tickets/{ticket_id}/notes", response_model=InternalNoteOut, status_code=201)
async def add_note(
    ticket_id: int,
    payload: InternalNoteCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.INBOX_REPLY.value)),
    db: AsyncSession = Depends(get_db),
) -> InternalNoteOut:
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found")
    note = await SupportService(db).add_internal_note(ticket, payload.body, ctx.user)
    return InternalNoteOut(
        id=note.id, author_label=note.author_label, body=note.body, created_at=note.created_at
    )
