"""Milestone 4 integration tests: LMS hierarchy, MCQ CSV/JSON import with validation errors, server-side timer auto-submit (#17), answer-key gating (#18), server scoring (#19), duplicate submit block (#6), exports (#20), and streaming file manager."""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook

from app.bot.worker_handlers import handle_working_bot_message_rich
from app.db.session import get_session_factory
from app.models.bots import ConnectedBot
from app.models.education import TestAttempt
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from tests.conftest import FakeTelegramVerifier


@pytest.mark.asyncio
async def test_m4_lms_mcq_import_timed_test_grading_gating_and_exports(app_client, test_settings, test_cipher) -> None:
    client: AsyncClient = app_client[0]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    h = {"X-CSRF-Token": login.json()["csrf_token"]}

    # 1. Courses → Subject → Chapter → Lesson → Resource → Batch → Enrolment
    course = (
        await client.post(
            "/api/v1/courses",
            json={"title": "Polity Masterclass", "exam_name": "UPSC", "language": "bilingual", "price_stars": 0, "status": "published"},
            headers=h,
        )
    ).json()
    subj = (await client.post(f"/api/v1/courses/{course['id']}/subjects", json={"title": "Constitution"}, headers=h)).json()
    chap = (await client.post(f"/api/v1/subjects/{subj['id']}/chapters", json={"title": "Fundamental Rights"}, headers=h)).json()
    lesson = (await client.post(f"/api/v1/chapters/{chap['id']}/lessons", json={"title": "Article 14"}, headers=h)).json()
    res = await client.post(f"/api/v1/lessons/{lesson['id']}/resources", json={"title": "Notes PDF", "resource_type": "pdf", "url": "https://example.com/notes.pdf"}, headers=h)
    assert res.status_code == 201

    batch = (await client.post("/api/v1/batches", json={"course_id": course["id"], "name": "Batch 2027"}, headers=h)).json()
    e1 = await client.post("/api/v1/enrolments", json={"course_id": course["id"], "batch_id": batch["id"], "telegram_user_id": 111000222}, headers=h)
    assert e1.status_code == 201
    e_dup = await client.post("/api/v1/enrolments", json={"course_id": course["id"], "telegram_user_id": 111000222}, headers=h)
    assert e_dup.status_code == 409

    # 2. Question Bank + CSV import with 1 bad row (valid rows succeed, bad row reported!)
    bank = (await client.post("/api/v1/question-banks", json={"name": "Polity Bank", "subject": "Polity"}, headers=h)).json()
    csv_bytes = (
        "external_code,question_text,option_a,option_b,option_c,option_d,correct_option,explanation,difficulty,topic\n"
        "Q1,\"भारत की राजधानी?\",\"मुंबई\",\"नई दिल्ली\",\"कोलकाता\",\"चेन्नई\",\"B\",\"नई दिल्ली राजधानी है।\",\"easy\",\"Geography\"\n"
        "Q2,\"2 + 2 = ?\",\"3\",\"4\",\"5\",\"6\",\"B\",\"Basic math\",\"easy\",\"Math\"\n"
        "Q3,\"\",\"A\",\"B\",\"C\",\"D\",\"A\",\"\",\"easy\",\"BadRow\"\n"
    ).encode("utf-8-sig")
    imp = await client.post(
        f"/api/v1/question-banks/{bank['id']}/import",
        files={"file": ("mcqs.csv", csv_bytes, "text/csv")},
        headers=h,
    )
    assert imp.status_code == 200
    assert imp.json()["imported"] == 2
    assert imp.json()["failed"] == 1
    assert imp.json()["errors"][0]["row"] == 3

    # JSON import with duplicate external_code reported cleanly
    json_bytes = json.dumps([
        {
            "external_code": "Q1",
            "question_text": "Dup",
            "options": [{"text": "A", "is_correct": True}, {"text": "B", "is_correct": False}],
        },
        {
            "external_code": "Q4",
            "question_text": "Capital of France?",
            "options": [{"text": "Paris", "is_correct": True}, {"text": "Lyon", "is_correct": False}],
            "explanation": "Paris is the capital.",
            "topic": "World",
        },
    ]).encode("utf-8")
    imp_json = await client.post(
        f"/api/v1/question-banks/{bank['id']}/import",
        files={"file": ("mcqs.json", json_bytes, "application/json")},
        headers=h,
    )
    assert imp_json.json()["imported"] == 1
    assert imp_json.json()["failed"] == 1

    # 3. Create timed mock test with FUTURE answer_key_release_at (tests #18 answer-key gating!)
    qs = (await client.get(f"/api/v1/questions?bank_id={bank['id']}")).json()
    assert len(qs) == 3
    q_ids = [q["id"] for q in qs]
    future_release = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    test = (
        await client.post(
            "/api/v1/tests",
            json={
                "title": "Polity Timed Mock",
                "duration_minutes": 15,
                "marks_per_question": 2.0,
                "negative_marks": 0.5,
                "max_attempts": 1,
                "instant_result": False,
                "leaderboard_enabled": True,
                "answer_key_release_at": future_release,
                "status": "published",
            },
            headers=h,
        )
    ).json()
    await client.post(f"/api/v1/tests/{test['id']}/questions", json={"question_ids": q_ids}, headers=h)

    # Start attempt — verify `is_correct` and `explanation` NEVER appear in response (#18)
    start = await client.post(f"/api/v1/tests/{test['id']}/attempts", json={"telegram_user_id": 111000222}, headers=h)
    assert start.status_code == 201
    assert "is_correct" not in start.text
    assert "explanation" not in start.text
    attempt_id = start.json()["attempt_id"]

    # Map correct & wrong options from owner question bank
    q_map = {q["id"]: q for q in qs}
    q0, q1 = qs[0], qs[1]
    correct_opt = next(o["id"] for o in q_map[q0["id"]]["options"] if o["is_correct"])
    wrong_opt = next(o["id"] for o in q_map[q1["id"]]["options"] if not o["is_correct"])

    # Answer 1 right (+2.0), 1 wrong (-0.5), 1 unattempted (0) → expected server score = 1.5
    await client.post(f"/api/v1/attempts/{attempt_id}/answer", json={"question_id": q0["id"], "selected_option_ids": [correct_opt]}, headers=h)
    await client.post(f"/api/v1/attempts/{attempt_id}/answer", json={"question_id": q1["id"], "selected_option_ids": [wrong_opt]}, headers=h)

    sub = await client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=h)
    assert sub.status_code == 200
    assert sub.json()["score"] == 1.5
    assert sub.json()["correct"] == 1
    assert sub.json()["incorrect"] == 1
    assert sub.json()["unattempted"] == 1
    assert sub.json()["answer_key_released"] is False

    # Duplicate submit blocked (#6)
    sub_dup = await client.post(f"/api/v1/attempts/{attempt_id}/submit", headers=h)
    assert sub_dup.status_code == 409

    # Answer key review blocked before release time (#18)
    locked = await client.get(f"/api/v1/attempts/{attempt_id}/review")
    assert locked.status_code == 403

    # 4. Expired server-side timer triggers auto-submit (#17)
    start2 = await client.post(f"/api/v1/tests/{test['id']}/attempts", json={"telegram_user_id": 111000333}, headers=h)
    att2_id = start2.json()["attempt_id"]
    async with get_session_factory()() as session:
        att2 = await session.get(TestAttempt, att2_id)
        assert att2 is not None
        att2.expires_at = datetime.now(UTC) - timedelta(seconds=10)
        await session.commit()

    late_ans = await client.post(
        f"/api/v1/attempts/{att2_id}/answer",
        json={"question_id": q0["id"], "selected_option_ids": [correct_opt]},
        headers=h,
    )
    assert late_ans.status_code == 200
    assert late_ans.json()["auto_submitted"] is True
    assert late_ans.json()["status"] == "auto_submitted"

    # 5. Analytics + CSV/XLSX result exports (#20)
    an = await client.get(f"/api/v1/tests/{test['id']}/analytics")
    assert an.status_code == 200
    assert an.json()["attempts"] == 2
    assert len(an.json()["leaderboard"]) == 2

    res_csv = await client.get(f"/api/v1/tests/{test['id']}/results/export?fmt=csv")
    assert res_csv.content.startswith(b"\xef\xbb\xbf")
    res_xlsx = await client.get(f"/api/v1/tests/{test['id']}/results/export?fmt=xlsx")
    wb = load_workbook(io.BytesIO(res_xlsx.content))
    assert wb.active is not None

    # 6. File Manager upload/download with SHA-256
    up = await client.post(
        "/api/v1/files",
        files={"file": ("notes.txt", b"Hindi notes: \xe0\xa4\xb8\xe0\xa5\x8d\xe0\xa4\xb5\xe0\xa4\xbe\xe0\xa4\x97\xe0\xa4\xa4", "text/plain")},
        headers=h,
    )
    assert up.status_code == 201
    fid = up.json()["id"]
    dl = await client.get(f"/api/v1/files/{fid}/download")
    assert dl.status_code == 200
    assert "स्वागत" in dl.content.decode("utf-8")

    # 7. Working bot /courses, /mycourses, /tests commands
    async with get_session_factory()() as session:
        owner = await StaffRepository(session).get_primary_owner()
        assert owner is not None
        bot = await BotService(session, test_settings, test_cipher, verifier=FakeTelegramVerifier()).register_bot(
            BotCreateRequest(name="Edu Bot", role="working", bot_token="7888999000:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_edu4", mode="polling"),
            actor=owner,
        )
        msg = SimpleNamespace(
            message_id=1,
            text="/courses",
            document=None,
            from_user=SimpleNamespace(id=111000222, first_name="Student", last_name="", username="stud", language_code="en", is_bot=False, is_premium=False),
        )
        r_courses = await handle_working_bot_message_rich(msg, session=session, bot_record=bot, settings=test_settings)
        assert "Polity Masterclass" in r_courses.text

        msg.text = "/mycourses"
        r_my = await handle_working_bot_message_rich(msg, session=session, bot_record=bot, settings=test_settings)
        assert "Polity Masterclass" in r_my.text

        msg.text = "/tests"
        r_tests = await handle_working_bot_message_rich(msg, session=session, bot_record=bot, settings=test_settings)
        assert "Polity Timed Mock" in r_tests.text
        _ = ConnectedBot
