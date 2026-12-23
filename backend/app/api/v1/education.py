"""Milestone 4 REST API routes: LMS (Courses/Curriculum/Batches/Enrolments), Question Bank/MCQ Import, Tests/Attempts/Grading/Results/Exports, and File Manager."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, get_app_settings, require_permission
from app.config import Settings
from app.core.rbac import Permission
from app.db.base import utcnow
from app.db.session import get_db
from app.models.education import (
    Batch,
    Chapter,
    Course,
    Enrolment,
    Lesson,
    Question,
    QuestionBank,
    QuestionOption,
    Resource,
    Subject,
    Test,
    TestAnswer,
    TestAttempt,
    TestQuestion,
    TestResult,
    TestSeries,
    TestSeriesItem,
)
from app.models.system import FileAsset
from app.services.audit_service import AuditService
from app.services.core_bot_service import slugify
from app.services.education_service import (
    build_mcq_sample_csv,
    build_mcq_sample_xlsx,
    build_results_csv,
    build_results_xlsx,
    get_attempt_questions_safe,
    get_test_analytics,
    grade_and_submit_attempt,
    import_mcqs,
    is_answer_key_released,
    save_attempt_answer,
    start_test_attempt,
)
from app.storage.adapter import LocalDiskStorageAdapter

router = APIRouter(tags=["education"])


# ---------- Schemas ----------
class CourseCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    description: str = ""
    exam_name: str = ""
    language: str = "bilingual"
    price_stars: int = Field(default=0, ge=0)
    access_type: str = "free"
    status: str = "draft"


class SimpleTitle(BaseModel):
    title: str = Field(..., min_length=1, max_length=180)
    order_index: int = 0


class LessonCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=180)
    body_text: str = ""
    is_free: bool = True
    is_preview: bool = False
    order_index: int = 0


class ResourceCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=180)
    resource_type: str = "pdf"
    url: str | None = None
    file_asset_id: str | None = None
    is_preview: bool = False


class BatchCreate(BaseModel):
    course_id: int
    name: str = Field(..., min_length=2, max_length=120)
    description: str = ""


class EnrolCreate(BaseModel):
    course_id: int
    telegram_user_id: int = Field(..., gt=0)
    batch_id: int | None = None
    source: str = "manual"


class BankCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=140)
    subject: str = ""
    exam_name: str = ""


class OptionInput(BaseModel):
    option_text: str = Field(..., min_length=1)
    is_correct: bool = False


class QuestionCreate(BaseModel):
    bank_id: int
    question_text: str = Field(..., min_length=1)
    explanation: str = ""
    difficulty: str = "medium"
    topic: str = ""
    options: list[OptionInput] = Field(..., min_length=2)


class TestCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    subject: str = ""
    topic: str = ""
    exam_name: str = ""
    duration_minutes: int = Field(default=30, ge=1, le=360)
    marks_per_question: float = Field(default=2.0, gt=0)
    negative_marks: float = Field(default=0.0, ge=0)
    max_attempts: int = Field(default=1, ge=1, le=50)
    randomize_questions: bool = False
    randomize_options: bool = False
    instant_result: bool = True
    leaderboard_enabled: bool = False
    answer_key_release_at: datetime | None = None
    status: str = "draft"


class AttachQuestionsRequest(BaseModel):
    question_ids: list[int]


class SeriesCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    description: str = ""
    exam_name: str = ""
    price_stars: int = Field(default=0, ge=0)
    test_ids: list[int] = Field(default_factory=list)


class AttemptStartRequest(BaseModel):
    telegram_user_id: int = Field(..., gt=0)


class AttemptAnswerRequest(BaseModel):
    question_id: int
    selected_option_ids: list[int]


# ---------- Courses & Curriculum ----------
@router.get("/courses")
async def list_courses(
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(Course).where(Course.deleted_at.is_(None)).order_by(Course.id.desc()))
    ).scalars().all()
    return [
        {
            "id": c.id,
            "slug": c.slug,
            "title": c.title,
            "description": c.description,
            "exam_name": c.exam_name,
            "language": c.language,
            "price_stars": c.price_stars,
            "access_type": c.access_type,
            "status": c.status,
            "subjects": [
                {
                    "id": s.id,
                    "title": s.title,
                    "chapters": [
                        {
                            "id": ch.id,
                            "title": ch.title,
                            "lessons": [
                                {
                                    "id": ls.id,
                                    "title": ls.title,
                                    "is_free": ls.is_free,
                                    "is_preview": ls.is_preview,
                                    "resources": [
                                        {
                                            "id": r.id,
                                            "title": r.title,
                                            "resource_type": r.resource_type,
                                            "url": r.url,
                                            "file_asset_id": r.file_asset_id,
                                            "version": r.version,
                                        }
                                        for r in ls.resources
                                        if r.deleted_at is None
                                    ],
                                }
                                for ls in ch.lessons
                            ],
                        }
                        for ch in s.chapters
                    ],
                }
                for s in c.subjects
            ],
        }
        for c in rows
    ]


@router.post("/courses", status_code=201)
async def create_course(
    payload: CourseCreate,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    slug = slugify(payload.title, 90)
    if (await db.execute(select(Course).where(Course.slug == slug))).scalar_one_or_none():
        slug = f"{slug}-{int(utcnow().timestamp()) % 10000}"
    course = Course(
        slug=slug,
        title=payload.title.strip(),
        description=payload.description,
        exam_name=payload.exam_name,
        language=payload.language,
        price_stars=payload.price_stars,
        access_type=payload.access_type,
        status=payload.status,
    )
    db.add(course)
    await db.flush()
    await AuditService(db).log(
        action="course.created", target_type="course", target_id=str(course.id), actor=ctx.user, details={"title": course.title}
    )
    await db.commit()
    return {"id": course.id, "slug": course.slug, "title": course.title, "status": course.status}


@router.patch("/courses/{course_id}/status")
async def update_course_status(
    course_id: int,
    status: str = Query(..., pattern=r"^(draft|published|archived)$"),
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    c = await db.get(Course, course_id)
    if c is None or c.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Course not found")
    c.status = status
    await db.commit()
    return {"id": c.id, "status": c.status}


@router.post("/courses/{course_id}/subjects", status_code=201)
async def add_subject(
    course_id: int,
    payload: SimpleTitle,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    s = Subject(course_id=course_id, title=payload.title.strip(), order_index=payload.order_index)
    db.add(s)
    await db.commit()
    return {"id": s.id, "title": s.title}


@router.post("/subjects/{subject_id}/chapters", status_code=201)
async def add_chapter(
    subject_id: int,
    payload: SimpleTitle,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ch = Chapter(subject_id=subject_id, title=payload.title.strip(), order_index=payload.order_index)
    db.add(ch)
    await db.commit()
    return {"id": ch.id, "title": ch.title}


@router.post("/chapters/{chapter_id}/lessons", status_code=201)
async def add_lesson(
    chapter_id: int,
    payload: LessonCreate,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ls = Lesson(
        chapter_id=chapter_id,
        title=payload.title.strip(),
        body_text=payload.body_text,
        is_free=payload.is_free,
        is_preview=payload.is_preview,
        order_index=payload.order_index,
    )
    db.add(ls)
    await db.commit()
    return {"id": ls.id, "title": ls.title}


@router.post("/lessons/{lesson_id}/resources", status_code=201)
async def add_resource(
    lesson_id: int,
    payload: ResourceCreate,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    r = Resource(
        lesson_id=lesson_id,
        title=payload.title.strip(),
        resource_type=payload.resource_type,
        url=payload.url,
        file_asset_id=payload.file_asset_id,
        is_preview=payload.is_preview,
    )
    db.add(r)
    await db.commit()
    return {"id": r.id, "title": r.title, "version": r.version}


# ---------- Batches & Enrolments ----------
@router.get("/batches")
async def list_batches(
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Batch).order_by(Batch.id.desc()))).scalars().all()
    return [{"id": b.id, "course_id": b.course_id, "name": b.name, "status": b.status} for b in rows]


@router.post("/batches", status_code=201)
async def create_batch(
    payload: BatchCreate,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    b = Batch(course_id=payload.course_id, name=payload.name.strip(), description=payload.description)
    db.add(b)
    await db.commit()
    return {"id": b.id, "name": b.name, "course_id": b.course_id}


@router.post("/enrolments", status_code=201)
async def enrol_student(
    payload: EnrolCreate,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    exists = (
        await db.execute(
            select(Enrolment).where(
                Enrolment.course_id == payload.course_id,
                Enrolment.telegram_user_id == payload.telegram_user_id,
            )
        )
    ).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="Student is already enrolled in this course")
    e = Enrolment(
        course_id=payload.course_id,
        batch_id=payload.batch_id,
        telegram_user_id=payload.telegram_user_id,
        source=payload.source,
    )
    db.add(e)
    await db.commit()
    return {"id": e.id, "course_id": e.course_id, "telegram_user_id": e.telegram_user_id}


# ---------- Question Bank & MCQ Import ----------
@router.get("/question-banks")
async def list_banks(
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(QuestionBank).where(QuestionBank.deleted_at.is_(None)).order_by(QuestionBank.id.desc()))
    ).scalars().all()
    return [{"id": b.id, "name": b.name, "subject": b.subject, "exam_name": b.exam_name} for b in rows]


@router.post("/question-banks", status_code=201)
async def create_bank(
    payload: BankCreate,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    b = QuestionBank(name=payload.name.strip(), subject=payload.subject, exam_name=payload.exam_name)
    db.add(b)
    await db.commit()
    return {"id": b.id, "name": b.name}


@router.get("/questions")
async def list_questions(
    bank_id: int | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Question).where(Question.deleted_at.is_(None)).order_by(Question.id.desc())
    if bank_id is not None:
        stmt = stmt.where(Question.bank_id == bank_id)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": q.id,
            "bank_id": q.bank_id,
            "external_code": q.external_code,
            "question_text": q.question_text,
            "question_type": q.question_type,
            "difficulty": q.difficulty,
            "topic": q.topic,
            "explanation": q.explanation,
            "options": [
                {"id": o.id, "option_text": o.option_text, "is_correct": o.is_correct}
                for o in q.options
            ],
        }
        for q in rows
    ]


@router.post("/questions", status_code=201)
async def create_question(
    payload: QuestionCreate,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    correct_cnt = sum(1 for o in payload.options if o.is_correct)
    if correct_cnt == 0:
        raise HTTPException(status_code=400, detail="Mark at least one option as correct")
    q = Question(
        bank_id=payload.bank_id,
        question_text=payload.question_text.strip(),
        explanation=payload.explanation,
        difficulty=payload.difficulty,
        topic=payload.topic,
        question_type="multi" if correct_cnt > 1 else "single",
    )
    db.add(q)
    await db.flush()
    for idx, o in enumerate(payload.options):
        db.add(QuestionOption(question_id=q.id, option_order=idx, option_text=o.option_text, is_correct=o.is_correct))
    await db.commit()
    return {"id": q.id}


@router.post("/question-banks/{bank_id}/import")
async def import_questions_endpoint(
    bank_id: int,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    content = await file.read()
    return await import_mcqs(db, bank_id=bank_id, filename=file.filename or "import.csv", content=content)


@router.get("/question-banks/sample-template")
async def download_mcq_sample(
    fmt: str = Query(default="csv", pattern=r"^(csv|xlsx)$"),
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
) -> Response:
    if fmt == "xlsx":
        return Response(
            content=build_mcq_sample_xlsx(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="mcq_import_sample.xlsx"'},
        )
    return Response(
        content=build_mcq_sample_csv(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="mcq_import_sample.csv"'},
    )


# ---------- Test Series & Timed Mock Tests ----------
@router.get("/test-series")
async def list_series(
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(TestSeries).where(TestSeries.deleted_at.is_(None)).order_by(TestSeries.id.desc()))
    ).scalars().all()
    return [
        {"id": s.id, "title": s.title, "exam_name": s.exam_name, "price_stars": s.price_stars, "status": s.status}
        for s in rows
    ]


@router.post("/test-series", status_code=201)
async def create_series(
    payload: SeriesCreate,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    s = TestSeries(
        title=payload.title.strip(),
        description=payload.description,
        exam_name=payload.exam_name,
        price_stars=payload.price_stars,
    )
    db.add(s)
    await db.flush()
    for idx, tid in enumerate(payload.test_ids):
        db.add(TestSeriesItem(series_id=s.id, test_id=tid, order_index=idx))
    await db.commit()
    return {"id": s.id, "title": s.title}


@router.get("/tests")
async def list_tests(
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(Test).where(Test.deleted_at.is_(None)).order_by(Test.id.desc()))).scalars().all()
    return [
        {
            "id": t.id,
            "title": t.title,
            "subject": t.subject,
            "topic": t.topic,
            "exam_name": t.exam_name,
            "duration_minutes": t.duration_minutes,
            "marks_per_question": t.marks_per_question,
            "negative_marks": t.negative_marks,
            "max_attempts": t.max_attempts,
            "instant_result": t.instant_result,
            "leaderboard_enabled": t.leaderboard_enabled,
            "answer_key_release_at": t.answer_key_release_at,
            "status": t.status,
        }
        for t in rows
    ]


@router.post("/tests", status_code=201)
async def create_test(
    payload: TestCreate,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    t = Test(**payload.model_dump())
    db.add(t)
    await db.commit()
    return {"id": t.id, "title": t.title, "status": t.status}


@router.post("/tests/{test_id}/questions")
async def attach_questions(
    test_id: int,
    payload: AttachQuestionsRequest,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    added = 0
    for idx, qid in enumerate(payload.question_ids):
        exists = (
            await db.execute(
                select(TestQuestion).where(TestQuestion.test_id == test_id, TestQuestion.question_id == qid)
            )
        ).scalar_one_or_none()
        if not exists:
            db.add(TestQuestion(test_id=test_id, question_id=qid, order_index=idx))
            added += 1
    await db.commit()
    return {"added": added}


@router.post("/tests/{test_id}/attempts", status_code=201)
async def start_attempt_endpoint(
    test_id: int,
    payload: AttemptStartRequest,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    test = await db.get(Test, test_id)
    if test is None or test.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Test not found")
    attempt = await start_test_attempt(db, test=test, telegram_user_id=payload.telegram_user_id)
    questions = await get_attempt_questions_safe(db, test=test, attempt=attempt)
    return {
        "attempt_id": attempt.id,
        "status": attempt.status,
        "started_at": attempt.started_at,
        "expires_at": attempt.expires_at,
        "questions": questions,
    }


@router.post("/attempts/{attempt_id}/answer")
async def save_answer_endpoint(
    attempt_id: int,
    payload: AttemptAnswerRequest,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(TestAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    test = await db.get(Test, attempt.test_id)
    assert test is not None
    return await save_attempt_answer(
        db,
        test=test,
        attempt=attempt,
        question_id=payload.question_id,
        selected_option_ids=payload.selected_option_ids,
    )


@router.post("/attempts/{attempt_id}/submit")
async def submit_attempt_endpoint(
    attempt_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(TestAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    test = await db.get(Test, attempt.test_id)
    assert test is not None
    if attempt.status != "in_progress":
        raise HTTPException(status_code=409, detail="Attempt has already been submitted")
    res = await grade_and_submit_attempt(db, test=test, attempt=attempt)
    released = is_answer_key_released(test, attempt)
    return {
        "attempt_id": attempt.id,
        "status": attempt.status,
        "score": res.score,
        "max_score": res.max_score,
        "correct": res.correct,
        "incorrect": res.incorrect,
        "unattempted": res.unattempted,
        "negative_marks": res.negative_marks,
        "accuracy_pct": res.accuracy_pct,
        "time_taken_seconds": res.time_taken_seconds,
        "answer_key_released": released,
    }


@router.get("/attempts/{attempt_id}/review")
async def review_attempt_endpoint(
    attempt_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(TestAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Attempt not found")
    test = await db.get(Test, attempt.test_id)
    assert test is not None
    if not is_answer_key_released(test, attempt):
        raise HTTPException(
            status_code=403,
            detail="Answer key and explanations are not released yet.",
        )
    qs = (await db.execute(select(Question).where(Question.id.in_(attempt.question_order or [])))).scalars().all()
    ans_map = {
        a.question_id: a
        for a in (await db.execute(select(TestAnswer).where(TestAnswer.attempt_id == attempt.id))).scalars().all()
    }
    return {
        "attempt_id": attempt.id,
        "items": [
            {
                "question_id": q.id,
                "question_text": q.question_text,
                "correct_option_ids": [o.id for o in q.options if o.is_correct],
                "selected_option_ids": ans_map[q.id].selected_option_ids if q.id in ans_map else [],
                "explanation": q.explanation,
            }
            for q in qs
        ],
    }


@router.get("/tests/{test_id}/analytics")
async def test_analytics_endpoint(
    test_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    test = await db.get(Test, test_id)
    if test is None or test.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Test not found")
    return await get_test_analytics(db, test)


@router.get("/tests/{test_id}/results")
async def list_test_results(
    test_id: int,
    ctx: AuthContext = Depends(require_permission(Permission.TESTS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(TestResult).where(TestResult.test_id == test_id).order_by(TestResult.score.desc())
        )
    ).scalars().all()
    return [
        {
            "attempt_id": r.attempt_id,
            "telegram_user_id": r.telegram_user_id,
            "score": r.score,
            "max_score": r.max_score,
            "correct": r.correct,
            "incorrect": r.incorrect,
            "unattempted": r.unattempted,
            "accuracy_pct": r.accuracy_pct,
            "time_taken_seconds": r.time_taken_seconds,
        }
        for r in rows
    ]


@router.get("/tests/{test_id}/results/export")
async def export_test_results(
    test_id: int,
    fmt: str = Query(default="csv", pattern=r"^(csv|xlsx)$"),
    ctx: AuthContext = Depends(require_permission(Permission.USERS_EXPORT.value)),
    db: AsyncSession = Depends(get_db),
) -> Response:
    test = await db.get(Test, test_id)
    if test is None:
        raise HTTPException(status_code=404, detail="Test not found")
    results = list(
        (await db.execute(select(TestResult).where(TestResult.test_id == test_id).order_by(TestResult.score.desc()))).scalars().all()
    )
    if fmt == "xlsx":
        return Response(
            content=build_results_xlsx(test, results),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="test-{test_id}-results.xlsx"'},
        )
    return Response(
        content=build_results_csv(test, results),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="test-{test_id}-results.csv"'},
    )


# ---------- File Manager (Streaming LocalDiskStorageAdapter) ----------
@router.get("/files")
async def list_files(
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(FileAsset).where(FileAsset.deleted_at.is_(None)).order_by(FileAsset.created_at.desc())
        )
    ).scalars().all()
    return [
        {
            "id": f.id,
            "original_filename": f.original_filename,
            "mime_type": f.mime_type,
            "size_bytes": f.size_bytes,
            "sha256": f.sha256,
            "created_at": f.created_at,
        }
        for f in rows
    ]


@router.post("/files", status_code=201)
async def upload_file(
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    adapter = LocalDiskStorageAdapter(settings.local_storage_path)
    orig = Path(file.filename or "upload.bin").name
    suffix = Path(orig).suffix
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    try:
        stored = adapter.save_stream(file.file, suffix=suffix, max_bytes=max_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    asset = FileAsset(
        owner_staff_id=ctx.user.id,
        original_filename=orig,
        storage_backend="local",
        storage_key=stored.storage_key,
        mime_type=file.content_type or "application/octet-stream",
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
    )
    db.add(asset)
    await db.commit()
    return {
        "id": asset.id,
        "original_filename": asset.original_filename,
        "size_bytes": asset.size_bytes,
        "sha256": asset.sha256,
    }


@router.get("/files/{file_id}/download")
async def download_file(
    file_id: str,
    ctx: AuthContext = Depends(require_permission(Permission.COURSES_VIEW.value)),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    asset = await db.get(FileAsset, file_id)
    if asset is None or asset.deleted_at is not None:
        raise HTTPException(status_code=404, detail="File not found")
    adapter = LocalDiskStorageAdapter(settings.local_storage_path)
    if not adapter.exists(asset.storage_key):
        raise HTTPException(status_code=404, detail="Stored file missing on disk")
    return StreamingResponse(
        adapter.open_read(asset.storage_key),
        media_type=asset.mime_type,
        headers={"Content-Disposition": f'attachment; filename="{asset.original_filename}"'},
    )
