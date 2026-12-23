# System Architecture

## 1. Purpose & Design Principles

This is a **single-owner personal Telegram automation and education management system** — not a multi-tenant SaaS platform. One immutable primary owner (identified by numeric `OWNER_TELEGRAM_ID`) controls all features, bots, data, and settings. Optional staff accounts operate strictly through server-side granular permissions.

Key principles:
- **Real backend enforcement**: No frontend-only authorization, no fake payment flows, no fabricated metrics.
- **Modular boundaries**: Handlers, domain services, repositories, ORM models, REST API routes, background workers, and storage adapters are strictly separated.
- **Idempotency first**: Telegram updates (`(bot_id, update_id)`), payments (`telegram_payment_charge_id`), deliveries, form submissions, and test attempts are protected by database uniqueness constraints and transactional locks.
- **Graceful resilience**: Webhook endpoints persist updates before acknowledging `200 OK`; Telegram `429 RetryAfter` and transient failures are handled gracefully with exponential backoff.

## 2. Components

```mermaid
flowchart TB
    Owner["Owner (Telegram + Web)"]
    Students["Students / Customers"]
    Staff["Staff (Limited Roles)"]
    TG["Telegram Bot API"]

    subgraph Backend["Backend Service (Python 3.12)"]
        API["FastAPI REST API + Webhook Router"]
        BotMgr["Multi-Bot Manager (aiogram 3.x)"]
        Services["Domain Services"]
        Worker["ARQ Async Worker"]
    end

    subgraph Storage["Persistence"]
        PG[("PostgreSQL 16")]
        Redis[("Redis 7")]
        FS["Storage Adapter (Local / S3)"]
    end

    Web["Next.js Dashboard (Vanilla CSS, EN/HI, Dark/Light)"]

    Students <--> TG
    Owner <--> TG
    TG <-->|"Webhook (Secret Token) / Polling"| BotMgr
    BotMgr --> Services
    Owner <--> Web
    Staff <--> Web
    Web <-->|"HttpOnly Cookie + CSRF"| API
    API --> Services
    Services --> PG
    Services --> Redis
    Services --> FS
    Redis <--> Worker
    Worker --> Services
    Worker --> TG
```

- **Component A — Owner Control Bot**: Private bot restricted strictly to `OWNER_TELEGRAM_ID` for `/stats`, `/health`, `/login` (one-time dashboard link), alerts, and approvals.
- **Component B — Working Bot(s)**: Registered in `connected_bots` (`role = 'working'`), sharing the single owner backend with per-bot settings, isolated `bot_id` references, and independent encrypted tokens.
- **Component C — Private Web Admin Dashboard**: Next.js App Router + Vanilla CSS design system, mobile-first for Android browsers, light/dark themes, English and Hindi (`Noto Sans Devanagari`) support.
- **Component D — Backend Service & Worker**: FastAPI + `aiogram 3.x` + ARQ async worker sharing SQLAlchemy 2.0 async models and domain services.
- **Component E — Database & File Storage**: PostgreSQL 16 (with Alembic migrations), Redis 7 (queues, rate limits, caching), and pluggable `StorageBackend` (local disk in Milestone 1, S3-compatible ready).

## 3. Milestone 1 Module Boundaries

- `app/config.py`: Pydantic settings loaded from env with startup validation.
- `app/core/`: Encryption (`crypto.py`), Argon2id/TOTP/CSRF/sessions (`security.py`), RBAC (`rbac.py`), redacted structured logging (`logging.py`), sliding-window rate limiting (`rate_limit.py`), safe error handlers (`errors.py`).
- `app/db/`: Async SQLAlchemy engine, session lifecycle, base mixins (`TimestampMixin`, `SoftDeleteMixin`).
- `app/models/`: ORM tables grouped cleanly (`system.py`, `bots.py`, `users.py`).
- `app/repositories/`: Pure query/persistence layer.
- `app/services/`: Business logic and cross-repository transactions.
- `app/bot/`: `MultiBotRegistry`, deduplicating & user-syncing middlewares, Owner Control Bot handlers, Working Bot handlers.
- `app/api/v1/`: Versioned FastAPI routes with centralized dependency auth/RBAC/CSRF.
- `app/storage/`: Streaming local disk storage adapter with SHA-256 verification.
- `app/workers/`: ARQ worker settings & async tasks.
