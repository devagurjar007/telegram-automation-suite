"""Milestone 3 Form Builder, field validation, registration review, and real CSV/XLSX export service."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime

from fastapi import HTTPException
from openpyxl import Workbook
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.forms_support import Form, FormAnswer, FormField, FormSubmission
from app.models.system import StaffUser
from app.models.users import TelegramUser, UserTag, UserTagAssignment
from app.schemas.forms_support import (
    FormCreateRequest,
    FormFieldInput,
    FormFieldOut,
    FormOut,
    FormSubmissionOut,
    FormUpdateRequest,
)
from app.services.audit_service import AuditService
from app.services.core_bot_service import slugify

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[\d\s\-()]{7,20}$")


def validate_field_answer(field: FormField, raw_value: str) -> tuple[bool, str]:
    """Validate a single answer against the field's type and rules. Returns (ok, error_msg)."""
    val = (raw_value or "").strip()
    if field.is_required and not val:
        return False, f"'{field.label}' is required."
    if not val:
        return True, ""

    rules = field.validation or {}
    if field.field_type in ("short_text", "long_text"):
        min_l = rules.get("min_length")
        max_l = rules.get("max_length")
        if min_l is not None and len(val) < int(min_l):
            return False, f"'{field.label}' must be at least {min_l} characters."
        if max_l is not None and len(val) > int(max_l):
            return False, f"'{field.label}' must be at most {max_l} characters."
    elif field.field_type == "number":
        try:
            num = float(val)
        except ValueError:
            return False, f"'{field.label}' must be a valid number."
        if rules.get("min_value") is not None and num < float(rules["min_value"]):
            return False, f"'{field.label}' must be >= {rules['min_value']}."
        if rules.get("max_value") is not None and num > float(rules["max_value"]):
            return False, f"'{field.label}' must be <= {rules['max_value']}."
    elif field.field_type == "email":
        if not EMAIL_RE.match(val):
            return False, f"'{field.label}' must be a valid email address."
    elif field.field_type == "phone":
        if not PHONE_RE.match(val):
            return False, f"'{field.label}' must be a valid phone number."
    elif field.field_type == "date":
        try:
            datetime.strptime(val, "%Y-%m-%d")
        except ValueError:
            return False, f"'{field.label}' must use YYYY-MM-DD format."
    elif field.field_type == "single_choice":
        allowed = [o.strip().lower() for o in (field.options or []) if o.strip()]
        if allowed and val.lower() not in allowed:
            return False, f"Please choose one of: {', '.join(field.options)}"
    elif field.field_type == "multi_choice":
        allowed = [o.strip().lower() for o in (field.options or []) if o.strip()]
        picks = [p.strip().lower() for p in val.split(",") if p.strip()]
        if not picks and field.is_required:
            return False, f"Select at least one option from: {', '.join(field.options)}"
        if allowed and any(p not in allowed for p in picks):
            return False, f"Valid options are: {', '.join(field.options)}"
    elif field.field_type == "consent":
        if field.is_required and val.lower() not in ("yes", "y", "true", "1", "agree", "हाँ", "हां"):
            return False, "Please reply 'yes' to accept consent and continue."
    return True, ""


def is_field_visible(field: FormField, answers: dict[str, str]) -> bool:
    if not field.condition_field_key:
        return True
    actual = (answers.get(field.condition_field_key) or "").strip().lower()
    expected = (field.condition_equals or "").strip().lower()
    return actual == expected


def serialize_form(form: Form, submission_count: int = 0) -> FormOut:
    return FormOut(
        id=form.id,
        bot_id=form.bot_id,
        slug=form.slug,
        title=form.title,
        description=form.description,
        purpose=form.purpose,
        start_message=form.start_message,
        completion_message=form.completion_message,
        allow_duplicates=form.allow_duplicates,
        require_consent=form.require_consent,
        consent_text=form.consent_text,
        auto_tag_slug=form.auto_tag_slug,
        notify_owner=form.notify_owner,
        is_enabled=form.is_enabled,
        fields=[
            FormFieldOut(
                id=f.id,
                field_key=f.field_key,
                label=f.label,
                description=f.description,
                placeholder=f.placeholder,
                field_type=f.field_type,  # type: ignore[arg-type]
                is_required=f.is_required,
                step_index=f.step_index,
                order_index=f.order_index,
                options=list(f.options or []),
                validation=dict(f.validation or {}),
                condition_field_key=f.condition_field_key,
                condition_equals=f.condition_equals,
            )
            for f in form.fields
        ],
        submission_count=submission_count,
        updated_at=form.updated_at,
    )


def serialize_submission(sub: FormSubmission, form_title: str = "") -> FormSubmissionOut:
    return FormSubmissionOut(
        id=sub.id,
        form_id=sub.form_id,
        form_title=form_title,
        bot_id=sub.bot_id,
        telegram_user_id=sub.telegram_user_id,
        status=sub.status,
        consent_accepted=sub.consent_accepted,
        reviewer_notes=sub.reviewer_notes,
        answers={a.field_key: a.value_text for a in (sub.answers or [])},
        submitted_at=sub.submitted_at,
        created_at=sub.created_at,
    )


def build_submissions_csv(form: Form, submissions: list[FormSubmission]) -> bytes:
    """UTF-8 BOM CSV so Excel displays Hindi Devanagari correctly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    keys = [f.field_key for f in form.fields]
    writer.writerow(["submission_id", "telegram_user_id", "status", "consent", "submitted_at", *keys])
    for sub in submissions:
        ans_map = {a.field_key: a.value_text for a in sub.answers}
        writer.writerow([
            sub.id,
            sub.telegram_user_id,
            sub.status,
            "yes" if sub.consent_accepted else "no",
            sub.submitted_at.isoformat() if sub.submitted_at else "",
            *[ans_map.get(k, "") for k in keys],
        ])
    return buf.getvalue().encode("utf-8-sig")


def build_submissions_xlsx(form: Form, submissions: list[FormSubmission]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Submissions"
    keys = [f.field_key for f in form.fields]
    ws.append(["submission_id", "telegram_user_id", "status", "consent", "submitted_at", *keys])
    for sub in submissions:
        ans_map = {a.field_key: a.value_text for a in sub.answers}
        ws.append([
            sub.id,
            sub.telegram_user_id,
            sub.status,
            "yes" if sub.consent_accepted else "no",
            sub.submitted_at.isoformat() if sub.submitted_at else "",
            *[ans_map.get(k, "") for k in keys],
        ])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class FormService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.audit = AuditService(session)

    async def list_forms(self, bot_id: int | None = None) -> list[tuple[Form, int]]:
        stmt = select(Form).where(Form.deleted_at.is_(None)).order_by(Form.id.desc())
        if bot_id is not None:
            stmt = stmt.where(Form.bot_id == bot_id)
        forms = list((await self.session.execute(stmt)).scalars().all())
        out: list[tuple[Form, int]] = []
        for f in forms:
            cnt = int(
                (
                    await self.session.execute(
                        select(func.count(FormSubmission.id)).where(
                            FormSubmission.form_id == f.id,
                            FormSubmission.status != "in_progress",
                        )
                    )
                ).scalar_one()
            )
            out.append((f, cnt))
        return out

    async def get_form(self, form_id: int) -> Form | None:
        stmt = select(Form).where(Form.id == form_id, Form.deleted_at.is_(None))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_slug(self, bot_id: int, slug: str) -> Form | None:
        stmt = select(Form).where(
            Form.bot_id == bot_id,
            Form.slug == slug,
            Form.deleted_at.is_(None),
            Form.is_enabled.is_(True),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(self, data: FormCreateRequest, actor: StaffUser) -> Form:
        slug = slugify(data.slug or data.title, 80)
        exists = await self.get_by_slug(data.bot_id, slug)
        if exists is not None:
            raise HTTPException(status_code=409, detail=f"Form slug '{slug}' already exists for this bot")
        form = Form(
            bot_id=data.bot_id,
            slug=slug,
            title=data.title.strip(),
            description=data.description,
            purpose=data.purpose,
            start_message=data.start_message,
            completion_message=data.completion_message,
            allow_duplicates=data.allow_duplicates,
            require_consent=data.require_consent,
            consent_text=data.consent_text,
            auto_tag_slug=data.auto_tag_slug,
            notify_owner=data.notify_owner,
            is_enabled=data.is_enabled,
        )
        self.session.add(form)
        await self.session.flush()
        if data.fields:
            await self._save_fields(form, data.fields)
        await self.audit.log(
            action="form.created",
            target_type="form",
            target_id=str(form.id),
            actor=actor,
            details={"title": form.title, "slug": form.slug, "purpose": form.purpose},
        )
        await self.session.commit()
        await self.session.refresh(form)
        return form

    async def update(self, form: Form, data: FormUpdateRequest, actor: StaffUser) -> Form:
        for k, v in data.model_dump(exclude_unset=True).items():
            setattr(form, k, v)
        await self.audit.log(
            action="form.updated",
            target_type="form",
            target_id=str(form.id),
            actor=actor,
            details={"title": form.title, "is_enabled": form.is_enabled},
        )
        await self.session.commit()
        await self.session.refresh(form)
        return form

    async def _save_fields(self, form: Form, fields: list[FormFieldInput]) -> None:
        seen: set[str] = set()
        for f in fields:
            if f.field_key in seen:
                raise HTTPException(status_code=400, detail=f"Duplicate field_key '{f.field_key}'")
            seen.add(f.field_key)
        await self.session.execute(delete(FormField).where(FormField.form_id == form.id))
        await self.session.flush()
        for idx, f in enumerate(fields):
            self.session.add(
                FormField(
                    form_id=form.id,
                    field_key=f.field_key,
                    label=f.label.strip(),
                    description=f.description,
                    placeholder=f.placeholder,
                    field_type=f.field_type,
                    is_required=f.is_required,
                    step_index=f.step_index,
                    order_index=f.order_index if f.order_index else idx,
                    options=f.options,
                    validation=f.validation,
                    condition_field_key=f.condition_field_key,
                    condition_equals=f.condition_equals,
                )
            )

    async def replace_fields(self, form: Form, fields: list[FormFieldInput], actor: StaffUser) -> Form:
        await self._save_fields(form, fields)
        await self.audit.log(
            action="form.fields_updated",
            target_type="form",
            target_id=str(form.id),
            actor=actor,
            details={"field_count": len(fields)},
        )
        await self.session.commit()
        await self.session.refresh(form)
        return form

    async def submit_direct(
        self,
        *,
        form: Form,
        telegram_user_id: int,
        answers: dict[str, str],
        consent_accepted: bool,
    ) -> FormSubmission:
        if not form.allow_duplicates:
            dup = (
                await self.session.execute(
                    select(FormSubmission).where(
                        FormSubmission.form_id == form.id,
                        FormSubmission.telegram_user_id == telegram_user_id,
                        FormSubmission.status.in_(("submitted", "approved")),
                    )
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(
                    status_code=409, detail="Duplicate submission prevented for this user."
                )

        if form.require_consent and not consent_accepted:
            raise HTTPException(status_code=400, detail="Consent confirmation is required.")

        # Validate only visible fields
        errors: list[str] = []
        for field in form.fields:
            if not is_field_visible(field, answers):
                continue
            ok, msg = validate_field_answer(field, answers.get(field.field_key, ""))
            if not ok:
                errors.append(msg)
        if errors:
            raise HTTPException(status_code=400, detail=" | ".join(errors))

        sub = FormSubmission(
            form_id=form.id,
            bot_id=form.bot_id,
            telegram_user_id=telegram_user_id,
            status="submitted",
            consent_accepted=consent_accepted or not form.require_consent,
            submitted_at=utcnow(),
        )
        self.session.add(sub)
        await self.session.flush()
        for field in form.fields:
            if not is_field_visible(field, answers):
                continue
            val = answers.get(field.field_key, "").strip()
            self.session.add(
                FormAnswer(
                    submission_id=sub.id,
                    field_key=field.field_key,
                    value_text=val,
                    answered_at=utcnow(),
                )
            )
        await self.session.commit()
        await self.session.refresh(sub)
        return sub

    async def review_submission(
        self,
        sub: FormSubmission,
        *,
        status: str,
        reviewer_notes: str,
        actor: StaffUser,
    ) -> FormSubmission:
        sub.status = status
        sub.reviewer_notes = reviewer_notes
        sub.reviewed_by_staff_id = actor.id

        # Auto-assign configured form tag on approval
        if status == "approved":
            form = await self.session.get(Form, sub.form_id)
            if form and form.auto_tag_slug:
                tag = (
                    await self.session.execute(
                        select(UserTag).where(UserTag.slug == form.auto_tag_slug)
                    )
                ).scalar_one_or_none()
                user = (
                    await self.session.execute(
                        select(TelegramUser).where(
                            TelegramUser.bot_id == sub.bot_id,
                            TelegramUser.telegram_user_id == sub.telegram_user_id,
                        )
                    )
                ).scalar_one_or_none()
                if tag and user:
                    exists = (
                        await self.session.execute(
                            select(UserTagAssignment).where(
                                UserTagAssignment.user_id == user.id,
                                UserTagAssignment.tag_id == tag.id,
                            )
                        )
                    ).scalar_one_or_none()
                    if not exists:
                        self.session.add(UserTagAssignment(user_id=user.id, tag_id=tag.id))

        await self.audit.log(
            action="registration.reviewed",
            target_type="form_submission",
            target_id=str(sub.id),
            actor=actor,
            details={"status": status},
        )
        await self.session.commit()
        await self.session.refresh(sub)
        return sub

    # ---------- Conversational Bot Runner ----------
    async def get_active_submission(self, bot_id: int, telegram_user_id: int) -> FormSubmission | None:
        stmt = (
            select(FormSubmission)
            .where(
                FormSubmission.bot_id == bot_id,
                FormSubmission.telegram_user_id == telegram_user_id,
                FormSubmission.status == "in_progress",
            )
            .order_by(FormSubmission.id.desc())
        )
        return (await self.session.execute(stmt)).scalars().first()

    async def start_bot_form(self, form: Form, telegram_user_id: int) -> str:
        if not form.allow_duplicates:
            dup = (
                await self.session.execute(
                    select(FormSubmission).where(
                        FormSubmission.form_id == form.id,
                        FormSubmission.telegram_user_id == telegram_user_id,
                        FormSubmission.status.in_(("submitted", "approved")),
                    )
                )
            ).scalar_one_or_none()
            if dup:
                return "You have already submitted this form."

        if not form.fields:
            return "This form has no questions configured yet."

        # Cancel any stale in-progress session
        prev = await self.get_active_submission(form.bot_id, telegram_user_id)
        if prev:
            await self.session.delete(prev)
            await self.session.flush()

        sub = FormSubmission(
            form_id=form.id,
            bot_id=form.bot_id,
            telegram_user_id=telegram_user_id,
            status="in_progress",
            current_field_index=0,
        )
        self.session.add(sub)
        await self.session.commit()
        first = form.fields[0]
        return f"{form.start_message}\n\n{self._format_prompt(first)}"

    def _format_prompt(self, field: FormField) -> str:
        opts = f"\nOptions: {', '.join(field.options)}" if field.options else ""
        req = "" if field.is_required else " (optional — send /skip)"
        return f"<b>{field.label}</b>{req}{opts}"

    async def handle_bot_form_input(
        self,
        *,
        sub: FormSubmission,
        text: str,
        file_id: str | None = None,
    ) -> str:
        form = await self.get_form(sub.form_id)
        if form is None:
            return "This form is no longer available."

        cmd = text.strip().lower()
        if cmd == "/cancel":
            await self.session.delete(sub)
            await self.session.commit()
            return "Form cancelled."

        fields = list(form.fields)
        if sub.current_field_index >= len(fields):
            sub.status = "submitted"
            sub.submitted_at = utcnow()
            await self.session.commit()
            return form.completion_message

        current = fields[sub.current_field_index]
        ans_val = "" if cmd == "/skip" and not current.is_required else (file_id or text).strip()
        ok, err = validate_field_answer(current, ans_val)
        if not ok:
            return f"⚠️ {err}\n\n{self._format_prompt(current)}"

        existing = (
            await self.session.execute(
                select(FormAnswer).where(
                    FormAnswer.submission_id == sub.id,
                    FormAnswer.field_key == current.field_key,
                )
            )
        ).scalar_one_or_none()
        if existing:
            existing.value_text = ans_val
            existing.file_id = file_id
        else:
            self.session.add(
                FormAnswer(
                    submission_id=sub.id,
                    field_key=current.field_key,
                    value_text=ans_val,
                    file_id=file_id,
                    answered_at=utcnow(),
                )
            )
        if current.field_type == "consent":
            sub.consent_accepted = True

        await self.session.flush()
        answers_map = {
            a.field_key: a.value_text
            for a in (
                await self.session.execute(
                    select(FormAnswer).where(FormAnswer.submission_id == sub.id)
                )
            ).scalars().all()
        }

        next_idx = sub.current_field_index + 1
        while next_idx < len(fields) and not is_field_visible(fields[next_idx], answers_map):
            next_idx += 1

        if next_idx >= len(fields):
            sub.status = "submitted"
            sub.submitted_at = utcnow()
            sub.current_field_index = next_idx
            await self.session.commit()
            return form.completion_message

        sub.current_field_index = next_idx
        await self.session.commit()
        return self._format_prompt(fields[next_idx])
