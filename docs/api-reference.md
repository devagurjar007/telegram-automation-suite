# REST API Reference Summary

All endpoints are mounted under `/api/v1`. Mutating requests (`POST`, `PUT`, `PATCH`, `DELETE`) require an `HttpOnly` session cookie and matching `X-CSRF-Token` header (except `/auth/login`, `/auth/magic`, and `/webhooks/telegram/{bot_public_id}`).

**Total routes:** 153 (148 authenticated/RBAC-guarded + 5 intentionally public/secret-verified endpoints).

## Intentionally Unguarded / External Endpoints (5)
| Method & Path | Guard |
|---|---|
| `GET /api/v1/health` | Public liveness probe (zero secrets) |
| `GET /api/v1/health/ready` | Public readiness probe (zero secrets) |
| `POST /api/v1/auth/login` | Rate-limited Argon2id password + optional TOTP |
| `POST /api/v1/auth/magic` | Single-use 5-min Control Bot token |
| `POST /api/v1/webhooks/telegram/{bot_public_id}` | Constant-time `X-Telegram-Bot-Api-Secret-Token` |

## Authenticated Route Groups
| Router File | Prefix / Resources | Minimum Permission |
|---|---|---|
| `auth.py` | `/auth/me`, `/auth/logout`, `/auth/totp/*` | Valid session |
| `bots.py` | `/bots`, `/bots/{id}/settings`, `/bots/{id}/verify`, `/bots/{id}/rotate-token` | `bots.view` / `bots.manage` / **Owner-only** (`rotate-token`) |
| `users.py` | `/users`, `/users/{id}`, `/users/{id}/ban`, `/users/tags`, `/users/export` | `users.view` / `users.edit` / `users.ban` / `users.export` |
| `system.py` | `/overview`, `/settings`, `/staff`, `/staff/roles`, `/activity-logs`, `/diagnostics` | `overview.view` / `audit.view` / `diagnostics.view` / **Owner-only** (`settings`, `staff`) |
| `core_bot.py` | `/welcomes`, `/menus`, `/menu-items`, `/templates`, `/auto-replies`, `/segments`, `/analytics/bot` | `bots.view` / `bots.manage` / `users.view` |
| `forms_support.py` | `/forms`, `/forms/{id}/submissions`, `/forms/{id}/export`, `/support/tickets`, `/support/tickets/{id}/reply`, `/support/tickets/{id}/notes` | `forms.*` / `inbox.*` (assigned-only isolation for staff) |
| `education.py` | `/courses`, `/subjects`, `/chapters`, `/lessons`, `/batches`, `/enrolments`, `/question-banks`, `/questions/import`, `/tests`, `/test-series`, `/attempts`, `/files` | `courses.*` / `tests.*` |
| `shop.py` | `/shop/summary`, `/product-categories`, `/products`, `/products/{id}/codes`, `/orders`, `/orders/{id}/retry-delivery`, `/transactions`, `/transactions/{id}/refund`, `/entitlements` | `shop.*` / `orders.*` / `payments.refund` |
| `comm_mod.py` | `/broadcasts`, `/broadcasts/{id}/{action}`, `/scheduled-jobs`, `/moderation/filters`, `/moderation/events`, `/moderation/force-join/check` | `broadcast.manage` / `moderation.manage` |
| `advanced.py` | `/workflows`, `/workflows/{id}/nodes`, `/workflows/{id}/run`, `/referrals`, `/coupons`, `/coupons/redeem`, `/analytics/overview`, `/backups`, `/ai/status`, `/ai/test` | `bots.*` / `users.*` / `shop.*` / `overview.view` / **Owner-only** (`backups`, `ai/*`) |
