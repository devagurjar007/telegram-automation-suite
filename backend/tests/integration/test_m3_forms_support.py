"""Milestone 3 tests: forms validation/duplicates/exports (CSV+XLSX), bot form runner, Forum Topics deduplication, and strict staff ticket isolation."""

from __future__ import annotations

import io
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.worker_handlers import handle_working_bot_message_rich
from app.config import Settings
from app.core.crypto import SecretCipher
from app.models.bots import ConnectedBot
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest, BotSettingsUpdate
from app.schemas.forms_support import FormCreateRequest, FormFieldInput
from app.services.bot_service import BotService
from app.services.form_service import FormService
from app.services.support_service import SupportService
from tests.conftest import FakeTelegramVerifier


class FakeSupportMessenger:
    def __init__(self) -> None:
        self.topics_created: list[tuple[int, str]] = []
        self.sent_messages: list[tuple[int, str, int | None]] = []
        self._next_topic = 9001

    async def create_forum_topic(self, bot: ConnectedBot, chat_id: int, title: str) -> int:
        tid = self._next_topic
        self._next_topic += 1
        self.topics_created.append((chat_id, title))
        return tid

    async def send_to_chat(
        self, bot: ConnectedBot, chat_id: int, text: str, thread_id: int | None = None
    ) -> int | None:
        self.sent_messages.append((chat_id, text, thread_id))
        return 1000 + len(self.sent_messages)


def _msg(user_id: int, text: str, first_name: str = "कविता", msg_id: int = 10):
    return SimpleNamespace(
        message_id=msg_id,
        text=text,
        document=None,
        from_user=SimpleNamespace(
            id=user_id,
            first_name=first_name,
            last_name="सिंह",
            username="kavita_prep",
            language_code="hi",
            is_bot=False,
            is_premium=False,
        ),
    )


@pytest.mark.asyncio
async def test_m3_forms_validation_duplicates_export_and_staff_ticket_isolation(app_client) -> None:
    client: AsyncClient = app_client[0]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    owner_csrf = login.json()["csrf_token"]
    h = {"X-CSRF-Token": owner_csrf}

    bot = (
        await client.post(
            "/api/v1/bots",
            json={
                "name": "Reg Bot",
                "role": "working",
                "bot_token": "7666777888:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_m3reg",
                "mode": "polling",
            },
            headers=h,
        )
    ).json()
    bot_id = bot["id"]

    # 1. Create registration form with email, conditional field, consent, no duplicates
    form = (
        await client.post(
            "/api/v1/forms",
            json={
                "bot_id": bot_id,
                "title": "UPSC Registration",
                "purpose": "registration",
                "allow_duplicates": False,
                "require_consent": True,
                "fields": [
                    {"field_key": "name", "label": "Full Name", "field_type": "short_text", "is_required": True},
                    {"field_key": "email", "label": "Email", "field_type": "email", "is_required": True},
                    {"field_key": "exam", "label": "Exam", "field_type": "single_choice", "options": ["UPSC", "SSC"], "is_required": True},
                    {"field_key": "optional_subject", "label": "UPSC Optional", "field_type": "short_text", "is_required": True, "condition_field_key": "exam", "condition_equals": "UPSC"},
                ],
            },
            headers=h,
        )
    ).json()
    form_id = form["id"]

    # Missing consent fails
    bad_consent = await client.post(
        f"/api/v1/forms/{form_id}/submit",
        json={"telegram_user_id": 111222333, "answers": {"name": "कविता", "email": "k@example.com", "exam": "SSC"}, "consent_accepted": False},
        headers=h,
    )
    assert bad_consent.status_code == 400

    # Invalid email fails
    bad_email = await client.post(
        f"/api/v1/forms/{form_id}/submit",
        json={"telegram_user_id": 111222333, "answers": {"name": "कविता", "email": "not-email", "exam": "SSC"}, "consent_accepted": True},
        headers=h,
    )
    assert bad_email.status_code == 400

    # SSC skips conditional UPSC Optional field and succeeds
    ok_sub = await client.post(
        f"/api/v1/forms/{form_id}/submit",
        json={"telegram_user_id": 111222333, "answers": {"name": "कविता", "email": "kavita@example.com", "exam": "SSC"}, "consent_accepted": True},
        headers=h,
    )
    assert ok_sub.status_code == 201
    sub_id = ok_sub.json()["id"]

    # Duplicate submission blocked
    dup = await client.post(
        f"/api/v1/forms/{form_id}/submit",
        json={"telegram_user_id": 111222333, "answers": {"name": "कविता", "email": "kavita@example.com", "exam": "SSC"}, "consent_accepted": True},
        headers=h,
    )
    assert dup.status_code == 409

    # Approve registration
    rev = await client.patch(
        f"/api/v1/submissions/{sub_id}/review",
        json={"status": "approved", "reviewer_notes": "Verified"},
        headers=h,
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "approved"

    # CSV export includes UTF-8 BOM + Devanagari name + no secrets
    csv_resp = await client.get(f"/api/v1/forms/{form_id}/export?fmt=csv")
    assert csv_resp.status_code == 200
    assert csv_resp.content.startswith(b"\xef\xbb\xbf")
    csv_text = csv_resp.content.decode("utf-8-sig")
    assert "कविता" in csv_text
    assert "AAHdq" not in csv_text

    # Real XLSX export opens cleanly via openpyxl
    xlsx_resp = await client.get(f"/api/v1/forms/{form_id}/export?fmt=xlsx")
    assert xlsx_resp.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_resp.content))
    ws = wb.active
    assert ws is not None
    rows = list(ws.iter_rows(values_only=True))
    assert rows[1][5] == "कविता"

    # 2. Support ticket isolation between two Support Agents
    agent1 = (
        await client.post(
            "/api/v1/staff",
            json={"email": "a1@test.example.com", "display_name": "Agent 1", "password": "StrongPassAgent1!2026", "role_slug": "support_agent"},
            headers=h,
        )
    ).json()
    await client.post(
        "/api/v1/staff",
        json={"email": "a2@test.example.com", "display_name": "Agent 2", "password": "StrongPassAgent2!2026", "role_slug": "support_agent"},
        headers=h,
    )

    from app.db.session import get_session_factory
    from app.models.bots import ConnectedBot as BotModel

    async with get_session_factory()() as session:
        b_row = await session.get(BotModel, bot_id)
        assert b_row is not None
        _, ticket, _ = await SupportService(session).record_inbound_message(
            bot=b_row, telegram_user_id=555000111, user_label="Student A", text="Need syllabus PDF"
        )
        ticket_id = ticket.id

    # Owner assigns ticket to Agent 1
    assign = await client.patch(
        f"/api/v1/inbox/tickets/{ticket_id}",
        json={"assigned_staff_id": agent1["id"]},
        headers=h,
    )
    assert assign.status_code == 200

    # Internal note added by owner
    note = await client.post(
        f"/api/v1/inbox/tickets/{ticket_id}/notes",
        json={"body": "Private escalation note"},
        headers=h,
    )
    assert note.status_code == 201

    # Logout owner → log in as Agent 2 (NOT assigned!)
    await client.post("/api/v1/auth/logout", headers=h)
    a2_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "a2@test.example.com", "password": "StrongPassAgent2!2026"},
    )
    a2_csrf = a2_login.json()["csrf_token"]

    assert (await client.get("/api/v1/inbox/tickets")).json() == []
    assert (await client.get(f"/api/v1/inbox/tickets/{ticket_id}")).status_code == 403
    assert (
        await client.post(
            f"/api/v1/inbox/tickets/{ticket_id}/reply",
            json={"text": "Unauthorized peek"},
            headers={"X-CSRF-Token": a2_csrf},
        )
    ).status_code == 403

    # Logout Agent 2 → Agent 1 CAN access & reply to assigned ticket
    await client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": a2_csrf})
    a1_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "a1@test.example.com", "password": "StrongPassAgent1!2026"},
    )
    a1_csrf = a1_login.json()["csrf_token"]
    assert len((await client.get("/api/v1/inbox/tickets")).json()) == 1
    assert (await client.get(f"/api/v1/inbox/tickets/{ticket_id}")).status_code == 200
    assert (
        await client.post(
            f"/api/v1/inbox/tickets/{ticket_id}/reply",
            json={"text": "Here is your syllabus!"},
            headers={"X-CSRF-Token": a1_csrf},
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_m3_bot_form_runner_and_forum_topic_deduplication(
    db_session: AsyncSession,
    test_settings: Settings,
    test_cipher: SecretCipher,
) -> None:
    owner = await StaffRepository(db_session).get_primary_owner()
    assert owner is not None

    bot_svc = BotService(db_session, test_settings, test_cipher, verifier=FakeTelegramVerifier())
    bot = await bot_svc.register_bot(
        BotCreateRequest(
            name="Forum Support Bot",
            role="working",
            bot_token="7777888999:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_m3bot",
            mode="polling",
        ),
        actor=owner,
    )
    await bot_svc.update_settings(
        bot,
        BotSettingsUpdate(forum_topics_enabled=True, support_group_chat_id=-100999888777),
        actor=owner,
    )

    # Create a quick 2-step form
    form = await FormService(db_session).create(
        FormCreateRequest(
            bot_id=bot.id,
            title="Quick Enquiry",
            slug="enquiry",
            completion_message="Enquiry received!",
            fields=[
                FormFieldInput(field_key="email", label="Your Email", field_type="email"),
                FormFieldInput(field_key="note", label="Your Question", field_type="short_text"),
            ],
        ),
        actor=owner,
    )

    messenger = FakeSupportMessenger()

    # Two support messages from same user → only ONE Forum Topic created!
    await handle_working_bot_message_rich(
        _msg(222333444, "First question"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
        support_messenger=messenger,
    )
    await handle_working_bot_message_rich(
        _msg(222333444, "Follow-up question"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
        support_messenger=messenger,
    )
    assert len(messenger.topics_created) == 1
    assert len(messenger.sent_messages) == 2
    assert messenger.sent_messages[0][2] == messenger.sent_messages[1][2]  # Same thread_id!

    # Start form → invalid email re-prompts → valid email advances → completion!
    p1 = await handle_working_bot_message_rich(
        _msg(222333444, f"/form {form.slug}"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "Your Email" in p1.text

    p_err = await handle_working_bot_message_rich(
        _msg(222333444, "bad-email"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "valid email" in p_err.text.lower()

    p2 = await handle_working_bot_message_rich(
        _msg(222333444, "student@example.com"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "Your Question" in p2.text

    p_done = await handle_working_bot_message_rich(
        _msg(222333444, "When does the new batch start?"),
        session=db_session,
        bot_record=bot,
        settings=test_settings,
    )
    assert "Enquiry received!" in p_done.text
