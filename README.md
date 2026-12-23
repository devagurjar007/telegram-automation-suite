# Personal Telegram Automation & Education Management Suite

Personal, **single-owner** Telegram automation system inspired by ModularBot's workflows — built with an original codebase for managing education channels, courses, PDFs/notes, MCQ quizzes, digital products (**Telegram Stars `XTR` only**), student support, and announcements.

> This is **not** a SaaS product. There is no public signup, no tenant billing, no plan tiers, and no customer bot-builder accounts.

## Current Status

- **Phase 1 (Milestones 1–8)**: `COMPLETED & TESTED` — all **35/35** dashboard pages live, **23/23** backend tests passing (on `aiosqlite`, 0 warnings, `ruff` clean), **39/39** Next.js routes compiled.
- See [docs/feature-checklist.md](docs/feature-checklist.md) and [docs/test-matrix.md](docs/test-matrix.md) for full details (including honest notes on deferred live Docker/PostgreSQL/Redis and physical Android checks).
- Production hosting/deployment is intentionally kept as a separate future phase.

## Documentation

- [Owner User Guide](docs/owner-guide.md)
- [Troubleshooting Guide](docs/troubleshooting.md)
- [Operational Runbook](docs/runbook.md)
- [REST API Reference](docs/api-reference.md)
- [Test Matrix (22 Mandatory Tests) & Mobile UI Checklist](docs/test-matrix.md)
- [Architecture Blueprint](docs/architecture.md)
- [Database Schema (All 66 Entities)](docs/database-schema.md)
- [Telegram Bot API Capabilities & Limitations](docs/telegram-api-limitations.md)
- [Security Model](docs/security-model.md)
- [Live Feature Checklist](docs/feature-checklist.md)

## Quick Local Development Setup

### 1. Prepare environment variables
```bash
cp .env.example .env
# Edit .env with your OWNER_TELEGRAM_ID, OWNER_EMAIL, OWNER_BOOTSTRAP_PASSWORD,
# APP_SECRET_KEY, and ENCRYPTION_KEY (Fernet).
```

### 2. Start local PostgreSQL & Redis
```bash
docker compose up -d
```

### 3. Backend (FastAPI + aiogram 3 + Alembic + ARQ)
```bash
cd backend
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Run the background worker in another shell:
```bash
cd backend && source .venv/bin/activate
arq app.workers.arq_worker.WorkerSettings
```

### 4. Run Automated Tests
```bash
cd backend && source .venv/bin/activate
pytest -v
```

### 5. Frontend (Next.js Admin Dashboard)
```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:3000` on desktop or your local dev preview.
