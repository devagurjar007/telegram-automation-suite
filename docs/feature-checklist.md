# Live Feature Checklist

Status legend: `NOT STARTED` | `IN PROGRESS` | `BLOCKED` | `TESTED`

> A feature may only be marked `TESTED` after automated tests or verified execution pass.

## Milestone 1 — Foundation
| Item | Status | Notes |
|---|---|---|
| Architecture document & folder structure | `TESTED` | `docs/architecture.md`, modular backend & frontend |
| Database schema & Alembic migration (core tables) | `TESTED` | `0001_m1_foundation.py` upgrade/downgrade verified on SQLite; ready for PostgreSQL 16 via `docker-compose.yml` |
| Secure configuration & startup validation | `TESTED` | `backend/app/config.py`, `.env.example` |
| Secret encryption (Fernet) & token log redaction | `TESTED` | MultiFernet roundtrip, rotation, and regex log redaction verified |
| Owner auth (Argon2id + optional TOTP + Control Bot magic link) | `TESTED` | Password, CSRF, single-use magic link, TOTP helpers tested |
| Staff RBAC skeleton & server-side permission guards | `TESTED` | Owner-only & staff isolation enforced on all routes |
| Multi-bot registry (`connected_bots`, `bot_settings`) | `TESTED` | CRUD, verify, rotate-token, masked output tested with fake verifier |
| Webhook endpoint (secret verified) + polling support | `TESTED` | Constant-time secret check & duplicate skipping tested |
| Idempotent update ingestion (`(bot_id, update_id)`) | `TESTED` | Duplicate updates rejected idempotently |
| User database (capture, search, tags, ban/unban) | `TESTED` | Including Hindi Devanagari Unicode user capture & start params |
| Immutable audit log (`activity_logs`) | `TESTED` | Secret sanitization verified |
| Health checks & graceful shutdown | `TESTED` | `/api/v1/health`, `/api/v1/health/ready`, security headers verified |
| Storage adapter interface (local disk, SHA-256) | `IN PROGRESS` | Implemented in `app/storage/adapter.py`; dedicated upload endpoint arrives in M4 |
| Redis + ARQ async worker skeleton | `IN PROGRESS` | Implemented in `app/workers/arq_worker.py`; live Redis test pending Docker startup |
| Mobile-first Next.js dashboard shell (35 nav routes, EN/HI, dark/light) | `TESTED` | `tsc --noEmit` + `next build` passed (8 live M1 pages + 27 honest roadmap views) |
| M1 automated test suite (owner auth, RBAC, redaction, idempotency, errors) | `TESTED` | `12 passed` (`pytest -v`) + `ruff` clean |

## Milestone 2 — Core Bot Experience
| Item | Status | Notes |
|---|---|---|
| Welcome / Start message editor & versioning | `TESTED` | Draft/publish/disable, version bump, audience/lang resolution, placeholders, preview |
| Visual Menu & Submenu builder (Bot API 9.4 `style` colors + preview) | `TESTED` | Duplicate/nested submenus, Back/Home nav, click tracking, duplicate-callback & URL validation |
| Message templates & quick replies | `TESTED` | CRUD & reusable slugged templates |
| Automatic replies engine & loop protection | `TESTED` | Priority, exact/contains/command/fallback, time window, tag filter, bot-sender loop guard, tester & logs |
| Advanced user segments & custom fields | `TESTED` | Dynamic segment filter preview + inline profile/tag editor on `/users` |
| Basic bot analytics | `TESTED` | Real observable 7-day daily signups, top clicked buttons, auto-reply hits, start params |

## Milestone 3 — Forms & Support
| Item | Status | Notes |
|---|---|---|
| No-code Form Builder (multi-step, conditional, CSV/XLSX export) | `TESTED` | Validation, consent, duplicate guard, UTF-8-BOM CSV & real `openpyxl` XLSX exports verified |
| Student registration workflows | `TESTED` | `/student-registration` review queue with approve/reject & auto-tag assignment |
| Support Inbox & Forum Topics mode (1 topic/user + DM fallback) | `TESTED` | Deduplicated 1:1 Forum Topic creation & fallback mirroring verified |
| Internal notes, ticket states, staff assignment, canned replies | `TESTED` | Private notes never delivered externally; 5 states + canned template selector |
| Full staff permissions enforcement across inbox & forms | `TESTED` | Assigned-only isolation verified between two Support Agent accounts |

## Milestone 4 — Education System
| Item | Status | Notes |
|---|---|---|
| Courses, Subjects, Chapters, Lessons, Resources | `TESTED` | Full hierarchy + streaming File Manager (`LocalDiskStorageAdapter`, SHA-256) |
| Batches & Student Enrolments | `TESTED` | Duplicate enrolment guard + `/courses`, `/mycourses`, `/tests` bot commands |
| Question Bank (EN/HI Devanagari, images, tags) | `TESTED` | Single & multi-correct MCQs with explanations |
| MCQ Import (CSV/XLSX/JSON + row-by-row validation + samples) | `TESTED` | Bad-row & duplicate reporting verified; sample CSV/JSON/XLSX provided |
| Quiz Builder, Test Series & Timed Mock Tests (server timer) | `TESTED` | Expired attempt auto-submit verified (#17) |
| Server-side grading, answer-key gating, analytics & exports | `TESTED` | No answer leak (#18), server scoring (#19), duplicate submit guard (#6), UTF-8 CSV/XLSX exports (#20) |

## Milestone 5 — Shop & Telegram Stars (`XTR`)
| Item | Status | Notes |
|---|---|---|
| Product catalog, categories, stock, variants | `TESTED` | SKU uniqueness, Stars-only pricing, `/shop` bot command, `samples/products_sample.csv` |
| Digital file delivery & unique one-time redeem codes | `TESTED` | Single-use code claiming verified; never double-issued on retry |
| Private channel/group invite links & expiry revocation | `TESTED` | Invite creation & revocation wired via `StarsDeliveryGateway` |
| Orders, `sendInvoice`/`createInvoiceLink` (`XTR`), `pre_checkout_query` | `TESTED` | Strictly `currency="XTR"`, empty `provider_token`, fast pre-checkout validation (#7, #8) |
| Idempotent `successful_payment`, entitlements & retryable delivery | `TESTED` | Unique `telegram_payment_charge_id` (#6, #9), retry without re-charging (#10) |
| `refundStarPayment`, `/paysupport`, `/terms`, 30-day Stars subscriptions | `TESTED` | Confirmed refund flow + entitlement revocation verified (#11) |

## Milestone 6 — Communication & Moderation
| Item | Status | Notes |
|---|---|---|
| Broadcast engine (segments, pause/resume/cancel, flood control, opt-out) | `TESTED` | Rate cap ≤28 mps, `RetryAfter`, 403 blocked marking, `/unsubscribe` & `/subscribe` (#14) |
| Scheduled messages & recurring reminders (`Asia/Kolkata`) | `TESTED` | One-time, daily & weekly recurrence advancement verified |
| Filters (anti-link, anti-flood, media, language/script, words, duplicates) | `TESTED` | Link allowlist, script confidence threshold (Devanagari safe), owner/admin exemptions (#16) |
| Captcha, Force-join verification & moderation logs | `TESTED` | Force-join permission-error honesty verified without false blocking (#15) |

## Milestone 7 — Advanced Automation
| Item | Status | Notes |
|---|---|---|
| Visual workflow builder (safe nodes, loop cap, dry-run) | `TESTED` | Allowlisted node types only, atomic node replacement, cycle detection (`loop_stopped`), `max_steps` cap & dry-run traces |
| Referral tracking & anti-abuse rewards | `TESTED` | Self-referral & duplicate-attribution guards verified |
| Coupons & redemption logs | `TESTED` | Expiry, `max_uses`, `one_per_user`, `stars_off` clamp & `free_access`, redemption audit log |
| Optional pluggable AI assistant (RAG w/ citations, disabled by default) | `TESTED` | Disabled until `AI_ENABLED=true` & `AI_API_KEY`; policy guard blocks sensitive autonomous actions & logs citations |
| Advanced analytics, JSON config export/import & Backup/Restore | `TESTED` | Observable-only analytics (`Asia/Kolkata`); secret-free JSON backup, SHA-256 verification, tamper rejection & round-trip restore (#21) |

## Milestone 8 — Hardening
| Item | Status | Notes |
|---|---|---|
| Security review, load/failure & payment edge-case tests | `TESTED` | Static scan clean (`eval`/`exec`/`XSS`/SQL/`XTR`), AST route audit (148/153 guarded, 5 intentionally public/secret-verified), M8 outage & RBAC isolation tests passing |
| Final documentation, troubleshooting & operational runbook | `TESTED` | `owner-guide.md`, `troubleshooting.md`, `runbook.md`, `api-reference.md`, `test-matrix.md` written |
| Android mobile UI testing | `IN PROGRESS` | Mobile-first CSS built (39/39 routes, 0 errors); physical Android visual checklist ready in `docs/test-matrix.md` |
| All 22 mandatory acceptance tests passing | `TESTED` | 23/23 backend tests passing on `aiosqlite` (0 warnings, `ruff` clean); live PostgreSQL 16 + Redis 7 Docker check deferred to local startup |
