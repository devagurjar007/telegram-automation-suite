"""Milestone 4 domain services: MCQ import/validation (CSV/XLSX/JSON), server-side timed test engine, grading, answer-key gating, analytics, and exports."""

from __future__ import annotations

import csv
import io
import json
import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.education import (
    Question,
    QuestionOption,
    Test,
    TestAnswer,
    TestAttempt,
    TestQuestion,
    TestResult,
)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def build_mcq_sample_csv() -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "external_code", "question_text", "option_a", "option_b", "option_c", "option_d",
        "correct_option", "explanation", "difficulty", "topic",
    ])
    w.writerow([
        "Q001", "What is the capital of India?", "Mumbai", "New Delhi", "Kolkata", "Chennai",
        "B", "New Delhi has been the capital of India since 1911.", "easy", "Geography",
    ])
    w.writerow([
        "Q002", "भारत का संविधान कब लागू हुआ?", "15 अगस्त 1947", "26 नवंबर 1949",
        "26 जनवरी 1950", "2 अक्टूबर 1950", "C",
        "भारतीय संविधान 26 जनवरी 1950 को लागू हुआ था।", "easy", "Indian Polity",
    ])
    return buf.getvalue().encode("utf-8-sig")


def build_mcq_sample_xlsx() -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "MCQs"
    ws.append([
        "external_code", "question_text", "option_a", "option_b", "option_c", "option_d",
        "correct_option", "explanation", "difficulty", "topic",
    ])
    ws.append([
        "Q001", "What is the capital of India?", "Mumbai", "New Delhi", "Kolkata", "Chennai",
        "B", "New Delhi has been the capital of India since 1911.", "easy", "Geography",
    ])
    ws.append([
        "Q002", "भारत का संविधान कब लागू हुआ?", "15 अगस्त 1947", "26 नवंबर 1949",
        "26 जनवरी 1950", "2 अक्टूबर 1950", "C",
        "भारतीय संविधान 26 जनवरी 1950 को लागू हुआ था।", "easy", "Indian Polity",
    ])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _parse_tabular_rows(filename: str, content: bytes) -> list[dict[str, Any]]:
    lower = filename.lower()
    if lower.endswith(".json"):
        data = json.loads(content.decode("utf-8-sig"))
        if not isinstance(data, list):
            raise ValueError("JSON import must be a list of question objects.")
        return data
    if lower.endswith(".csv"):
        reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
        return [dict(row) for row in reader]
    if lower.endswith(".xlsx"):
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb.active
        assert ws is not None
        rows_iter = ws.iter_rows(values_only=True)
        headers = [str(h or "").strip() for h in next(rows_iter, [])]
        return [dict(zip(headers, r, strict=False)) for r in rows_iter]
    raise ValueError("Unsupported format. Upload .csv, .xlsx, or .json.")


async def import_mcqs(
    session: AsyncSession,
    *,
    bank_id: int,
    filename: str,
    content: bytes,
) -> dict[str, Any]:
    """Validate and import MCQs row-by-row, reporting exact errors without crashing valid rows."""
    try:
        rows = _parse_tabular_rows(filename, content)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse import file: {exc}") from exc

    existing_codes = {
        str(r[0])
        for r in (
            await session.execute(
                select(Question.external_code).where(
                    Question.bank_id == bank_id,
                    Question.external_code.is_not(None),
                    Question.deleted_at.is_(None),
                )
            )
        ).all()
    }
    seen_codes: set[str] = set(existing_codes)
    imported = 0
    errors: list[dict[str, Any]] = []

    for idx, row in enumerate(rows, start=1):
        try:
            q_text = str(row.get("question_text") or "").strip()
            if not q_text:
                raise ValueError("Missing question_text")

            ext_code = str(row.get("external_code") or "").strip() or None
            if ext_code:
                if ext_code in seen_codes:
                    raise ValueError(f"Duplicate external_code '{ext_code}'")
                seen_codes.add(ext_code)

            difficulty = str(row.get("difficulty") or "medium").strip().lower()
            if difficulty not in ("easy", "medium", "hard"):
                raise ValueError(f"Invalid difficulty '{difficulty}' (use easy/medium/hard)")

            explanation = str(row.get("explanation") or "").strip()
            topic = str(row.get("topic") or "").strip()

            options_payload: list[tuple[str, bool]] = []
            if "options" in row and isinstance(row["options"], list):
                for opt in row["options"]:
                    opt_txt = str(opt.get("text") or "").strip()
                    if opt_txt:
                        options_payload.append((opt_txt, bool(opt.get("is_correct"))))
            else:
                letter_map = {"A": "option_a", "B": "option_b", "C": "option_c", "D": "option_d", "E": "option_e"}
                corr_raw = str(row.get("correct_option") or "").strip().upper()
                corr_set = {c.strip() for c in corr_raw.split(",") if c.strip()}
                if not corr_set:
                    raise ValueError("Missing correct_option (e.g. A, B, C, or D)")
                for letter, col in letter_map.items():
                    val = str(row.get(col) or "").strip()
                    if val:
                        options_payload.append((val, letter in corr_set))
                if not any(letter in letter_map for letter in corr_set):
                    raise ValueError(f"Invalid correct_option '{corr_raw}'")

            if len(options_payload) < 2:
                raise ValueError("At least 2 options are required")
            correct_count = sum(1 for _, ok in options_payload if ok)
            if correct_count == 0:
                raise ValueError("No valid option marked as correct")

            q = Question(
                bank_id=bank_id,
                external_code=ext_code,
                question_text=q_text,
                question_type="multi" if correct_count > 1 else "single",
                explanation=explanation,
                difficulty=difficulty,
                topic=topic,
            )
            session.add(q)
            await session.flush()
            for o_idx, (txt, ok) in enumerate(options_payload):
                session.add(
                    QuestionOption(
                        question_id=q.id,
                        option_order=o_idx,
                        option_text=txt,
                        is_correct=ok,
                    )
                )
            imported += 1
        except Exception as exc:
            errors.append({"row": idx, "error": str(exc)})

    await session.commit()
    return {
        "total_rows": len(rows),
        "imported": imported,
        "failed": len(errors),
        "errors": errors,
    }


def is_answer_key_released(test: Test, attempt: TestAttempt, now_utc: datetime | None = None) -> bool:
    """Ensure correct answers & explanations NEVER leak before configured release time."""
    if attempt.status == "in_progress":
        return False
    now = now_utc or datetime.now(UTC)
    release = _aware(test.answer_key_release_at)
    if release is not None:
        return now >= release
    return bool(test.instant_result)


async def start_test_attempt(
    session: AsyncSession,
    *,
    test: Test,
    telegram_user_id: int,
) -> TestAttempt:
    now = utcnow()
    if test.status != "published":
        raise HTTPException(status_code=400, detail="Test is not published yet.")
    if test.starts_at and now < _aware(test.starts_at):  # type: ignore[operator]
        raise HTTPException(status_code=400, detail="Test window has not opened yet.")
    if test.ends_at and now > _aware(test.ends_at):  # type: ignore[operator]
        raise HTTPException(status_code=400, detail="Test window has closed.")

    prev_attempts = (
        await session.execute(
            select(TestAttempt)
            .where(TestAttempt.test_id == test.id, TestAttempt.telegram_user_id == telegram_user_id)
            .order_by(TestAttempt.attempt_number.desc())
        )
    ).scalars().all()
    if prev_attempts:
        active = next((a for a in prev_attempts if a.status == "in_progress"), None)
        if active is not None:
            if now >= _aware(active.expires_at):  # type: ignore[operator]
                await grade_and_submit_attempt(session, test=test, attempt=active, auto_submitted=True)
            else:
                return active
        if len(prev_attempts) >= test.max_attempts:
            raise HTTPException(status_code=409, detail="Maximum allowed attempts reached for this test.")

    tqs = (
        await session.execute(
            select(TestQuestion)
            .where(TestQuestion.test_id == test.id)
            .order_by(TestQuestion.order_index.asc(), TestQuestion.id.asc())
        )
    ).scalars().all()
    q_ids = [tq.question_id for tq in tqs]
    if not q_ids:
        raise HTTPException(status_code=400, detail="Test has no questions attached yet.")
    if test.randomize_questions:
        random.shuffle(q_ids)

    attempt = TestAttempt(
        test_id=test.id,
        telegram_user_id=telegram_user_id,
        attempt_number=len(prev_attempts) + 1,
        status="in_progress",
        question_order=q_ids,
        started_at=now,
        expires_at=now + timedelta(minutes=test.duration_minutes),
    )
    session.add(attempt)
    await session.commit()
    await session.refresh(attempt)
    return attempt


async def get_attempt_questions_safe(
    session: AsyncSession, *, test: Test, attempt: TestAttempt
) -> list[dict[str, Any]]:
    """Return questions WITHOUT leaking `is_correct` or `explanation` while attempt is active."""
    q_ids = list(attempt.question_order or [])
    if not q_ids:
        return []
    rows = (
        await session.execute(select(Question).where(Question.id.in_(q_ids)))
    ).scalars().all()
    by_id = {q.id: q for q in rows}
    out: list[dict[str, Any]] = []
    for qid in q_ids:
        q = by_id.get(qid)
        if q is None:
            continue
        opts = list(q.options)
        if test.randomize_options:
            random.shuffle(opts)
        out.append({
            "id": q.id,
            "question_text": q.question_text,
            "image_url": q.image_url,
            "question_type": q.question_type,
            "topic": q.topic,
            "difficulty": q.difficulty,
            "options": [{"id": o.id, "option_text": o.option_text} for o in opts],
        })
    return out


async def save_attempt_answer(
    session: AsyncSession,
    *,
    test: Test,
    attempt: TestAttempt,
    question_id: int,
    selected_option_ids: list[int],
) -> dict[str, Any]:
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="Attempt is already submitted.")
    now = utcnow()
    if now > _aware(attempt.expires_at):  # type: ignore[operator]
        result = await grade_and_submit_attempt(session, test=test, attempt=attempt, auto_submitted=True)
        return {"auto_submitted": True, "score": result.score, "status": attempt.status}

    if question_id not in (attempt.question_order or []):
        raise HTTPException(status_code=400, detail="Question does not belong to this attempt.")

    existing = (
        await session.execute(
            select(TestAnswer).where(
                TestAnswer.attempt_id == attempt.id,
                TestAnswer.question_id == question_id,
            )
        )
    ).scalar_one_or_none()
    clean_ids = sorted({int(i) for i in selected_option_ids})
    if existing:
        existing.selected_option_ids = clean_ids
        existing.saved_at = now
    else:
        session.add(
            TestAnswer(
                attempt_id=attempt.id,
                question_id=question_id,
                selected_option_ids=clean_ids,
                saved_at=now,
            )
        )
    await session.commit()
    return {"saved": True, "auto_submitted": False}


async def grade_and_submit_attempt(
    session: AsyncSession,
    *,
    test: Test,
    attempt: TestAttempt,
    auto_submitted: bool = False,
) -> TestResult:
    """Strictly server-side grading with duplicate-submission protection."""
    existing_result = (
        await session.execute(select(TestResult).where(TestResult.attempt_id == attempt.id))
    ).scalar_one_or_none()
    if existing_result is not None:
        return existing_result

    now = utcnow()
    q_ids = list(attempt.question_order or [])
    tqs = (
        await session.execute(select(TestQuestion).where(TestQuestion.test_id == test.id))
    ).scalars().all()
    marks_map = {tq.question_id: (tq.marks_override if tq.marks_override is not None else test.marks_per_question) for tq in tqs}

    questions = (
        await session.execute(select(Question).where(Question.id.in_(q_ids)))
    ).scalars().all()
    q_by_id = {q.id: q for q in questions}

    answers = (
        await session.execute(select(TestAnswer).where(TestAnswer.attempt_id == attempt.id))
    ).scalars().all()
    ans_by_qid = {a.question_id: a for a in answers}

    attempted = 0
    correct = 0
    incorrect = 0
    positive = 0.0
    negative = 0.0
    max_score = 0.0
    topic_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"correct": 0, "incorrect": 0, "unattempted": 0})

    for qid in q_ids:
        q = q_by_id.get(qid)
        if q is None:
            continue
        q_marks = float(marks_map.get(qid, test.marks_per_question))
        max_score += q_marks
        correct_ids = sorted(o.id for o in q.options if o.is_correct)
        ans = ans_by_qid.get(qid)
        selected = sorted(int(x) for x in (ans.selected_option_ids if ans else []))
        topic_key = q.topic or "General"

        if not selected:
            topic_stats[topic_key]["unattempted"] += 1
            if ans:
                ans.is_correct = None
                ans.marks_awarded = 0.0
            continue

        attempted += 1
        if selected == correct_ids:
            correct += 1
            positive += q_marks
            topic_stats[topic_key]["correct"] += 1
            if ans:
                ans.is_correct = True
                ans.marks_awarded = q_marks
        else:
            incorrect += 1
            negative += float(test.negative_marks)
            topic_stats[topic_key]["incorrect"] += 1
            if ans:
                ans.is_correct = False
                ans.marks_awarded = -float(test.negative_marks)

    unattempted = len(q_ids) - attempted
    final_score = round(positive - negative, 2)
    accuracy = round((correct / attempted) * 100.0, 2) if attempted > 0 else 0.0
    started = _aware(attempt.started_at) or now
    elapsed = max(0, int((min(now, _aware(attempt.expires_at) or now) - started).total_seconds()))

    attempt.status = "auto_submitted" if auto_submitted else "submitted"
    attempt.submitted_at = now

    result = TestResult(
        attempt_id=attempt.id,
        test_id=test.id,
        telegram_user_id=attempt.telegram_user_id,
        total_questions=len(q_ids),
        attempted=attempted,
        unattempted=unattempted,
        correct=correct,
        incorrect=incorrect,
        positive_marks=round(positive, 2),
        negative_marks=round(negative, 2),
        score=final_score,
        max_score=round(max_score, 2),
        accuracy_pct=accuracy,
        time_taken_seconds=elapsed,
        breakdown={"topics": dict(topic_stats)},
        graded_at=now,
    )
    session.add(result)
    await session.commit()
    await session.refresh(result)
    return result


def build_results_csv(test: Test, results: list[TestResult]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([
        "attempt_id", "telegram_user_id", "total_questions", "attempted", "unattempted",
        "correct", "incorrect", "positive_marks", "negative_marks", "score", "max_score",
        "accuracy_pct", "time_taken_seconds", "graded_at",
    ])
    for r in results:
        w.writerow([
            r.attempt_id, r.telegram_user_id, r.total_questions, r.attempted, r.unattempted,
            r.correct, r.incorrect, r.positive_marks, r.negative_marks, r.score, r.max_score,
            r.accuracy_pct, r.time_taken_seconds, r.graded_at.isoformat(),
        ])
    return buf.getvalue().encode("utf-8-sig")


def build_results_xlsx(test: Test, results: list[TestResult]) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Results"
    ws.append([
        "attempt_id", "telegram_user_id", "total_questions", "attempted", "unattempted",
        "correct", "incorrect", "positive_marks", "negative_marks", "score", "max_score",
        "accuracy_pct", "time_taken_seconds", "graded_at",
    ])
    for r in results:
        ws.append([
            r.attempt_id, r.telegram_user_id, r.total_questions, r.attempted, r.unattempted,
            r.correct, r.incorrect, r.positive_marks, r.negative_marks, r.score, r.max_score,
            r.accuracy_pct, r.time_taken_seconds, r.graded_at.isoformat(),
        ])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def get_test_analytics(session: AsyncSession, test: Test) -> dict[str, Any]:
    results = (
        await session.execute(
            select(TestResult)
            .where(TestResult.test_id == test.id)
            .order_by(TestResult.score.desc(), TestResult.time_taken_seconds.asc())
        )
    ).scalars().all()
    if not results:
        return {"attempts": 0, "avg_score": 0, "avg_accuracy_pct": 0, "leaderboard": [], "question_error_rates": []}

    avg_score = round(sum(r.score for r in results) / len(results), 2)
    avg_acc = round(sum(r.accuracy_pct for r in results) / len(results), 2)
    leaderboard = [
        {"rank": idx, "telegram_user_id": r.telegram_user_id, "score": r.score, "accuracy_pct": r.accuracy_pct, "time_taken_seconds": r.time_taken_seconds}
        for idx, r in enumerate(results[:50], start=1)
    ] if test.leaderboard_enabled else []

    # Question-wise error rates
    q_counts = (
        await session.execute(
            select(TestAnswer.question_id, TestAnswer.is_correct, func.count(TestAnswer.id))
            .join(TestAttempt, TestAttempt.id == TestAnswer.attempt_id)
            .where(TestAttempt.test_id == test.id, TestAnswer.is_correct.is_not(None))
            .group_by(TestAnswer.question_id, TestAnswer.is_correct)
        )
    ).all()
    stats_map: dict[int, dict[str, int]] = defaultdict(lambda: {"right": 0, "wrong": 0})
    for qid, is_ok, cnt in q_counts:
        stats_map[int(qid)]["right" if is_ok else "wrong"] += int(cnt)
    error_rates = []
    for qid, st in stats_map.items():
        tot = st["right"] + st["wrong"]
        error_rates.append({
            "question_id": qid,
            "attempts": tot,
            "error_rate_pct": round((st["wrong"] / tot) * 100.0, 1) if tot else 0.0,
        })
    error_rates.sort(key=lambda x: x["error_rate_pct"], reverse=True)

    return {
        "attempts": len(results),
        "avg_score": avg_score,
        "avg_accuracy_pct": avg_acc,
        "leaderboard": leaderboard,
        "question_error_rates": error_rates,
    }
