# Database Schema & Entity Plan

All numeric Telegram IDs (`telegram_user_id`, `chat_id`, `message_id`, `message_thread_id`, `update_id`) use PostgreSQL **`BIGINT`** (signed 64-bit) to safely cover Telegram's 52-bit+ ID ranges. All timestamps use **`TIMESTAMPTZ`** stored in UTC and displayed in `Asia/Kolkata` by default.

## Implemented in Milestone 1 Migration (`0001_m1_foundation.py`)

| Table | Purpose | Key Constraints / Notes |
|---|---|---|
| `owner_settings` | Singleton owner configuration (TZ, language, privacy, retention, notification prefs) | `id = 1` check constraint, immutable `owner_telegram_id` (`BIGINT`) |
| `staff_roles` | Named roles (`Owner`, `Support Agent`, `Content Manager`, `Test Manager`, `Moderator`) | Unique `slug`, `is_system` flag |
| `staff_permissions` | Granular permission grants per role (`role_id`, `permission_code`) | Unique `(role_id, permission_code)` |
| `staff_users` | Owner + invited staff accounts (email, Argon2id hash, optional `telegram_user_id`, encrypted TOTP secret) | Unique `email`, unique nullable `telegram_user_id`, `is_owner` flag (at most one primary owner enforced in app + partial unique index) |
| `staff_sessions` | Active dashboard sessions (hashed token, CSRF token hash, IP, UA, expiry, revoked_at) | Unique `session_token_hash`, indexed `staff_user_id`, `expires_at` |
| `connected_bots` | Personal bot registry (`control` / `working`), public UUID, encrypted token, webhook secret hash, username, status | Unique `public_id`, unique nullable `telegram_bot_id` (`BIGINT`); **token never returned in API** |
| `bot_settings` | Per-bot operational config (commands, mode, privacy toggles, welcome flag, support group ID, language) | 1:1 FK `bot_id` → `connected_bots.id` |
| `telegram_updates` | Durable idempotent update log (`bot_id`, `update_id`, type, status, error, raw JSON payload) | **Unique `(bot_id, update_id)`** — prevents duplicate processing |
| `telegram_users` | End users / students who interacted with a bot | Unique `(bot_id, telegram_user_id)`, indexed `username`, `is_blocked`, `is_banned`, `soft delete` |
| `user_profiles` | Extended student profile (phone, email, exam target, notes, custom fields `JSONB`) | 1:1 FK `user_id` → `telegram_users.id` |
| `user_preferences` | Notification opt-ins, preferred language (`en`/`hi`), timezone | 1:1 FK `user_id` → `telegram_users.id` |
| `user_tags` | Reusable segmentation tags with color and description | Unique `slug` |
| `user_tag_assignments` | M:N link between `telegram_users` and `user_tags` | PK/unique `(user_id, tag_id)` |
| `activity_logs` | Immutable audit trail (actor, action, target, metadata JSONB, IP) | Append-only; indexed `(created_at DESC)`, `action`, `actor_id` |
| `file_assets` | Canonical uploaded file registry (storage key, MIME, size, SHA-256, owner) | Unique `storage_key`, indexed `sha256` |
| `backups` | Backup archive records, checksums, verification status | Indexed `created_at DESC` |

## Reserved for Milestones 2–7 (Full 66-Entity Blueprint)

- **M2 — Core Bot**: `welcome_messages`, `menus`, `menu_items`, `message_templates`, `auto_reply_rules` *(+ helper: `menu_click_events`)*
- **M3 — Forms & Support**: `forms`, `form_fields`, `form_submissions`, `form_answers`, `conversations`, `conversation_messages`, `support_tickets`, `support_assignments`, `internal_notes`
- **M4 — Education & Quizzes**: `course_categories`, `courses`, `subjects`, `chapters`, `lessons`, `resources`, `batches`, `enrolments`, `question_banks`, `questions`, `question_options`, `tests`, `test_sections`, `test_questions`, `test_attempts`, `test_answers`, `test_results` *(+ helpers: `test_series`, `test_series_items`)*
- **M5 — Shop & Stars (`XTR`)**: `product_categories`, `products`, `product_files`, `product_codes`, `orders`, `order_items`, `payment_transactions`, `payment_refunds`, `access_entitlements` *(unique `telegram_payment_charge_id`)*
- **M6 — Communication & Moderation**: `broadcasts`, `broadcast_recipients`, `scheduled_jobs`, `filters`, `moderation_events`
- **M7 — Automation & Growth**: `automation_workflows`, `workflow_nodes`, `workflow_executions`, `referrals`, `coupons`, `coupon_redemptions` *(+ helpers: `ai_usage_logs`, `bot_file_cache`)*

## Retention & Deletion Policy

- **`telegram_updates`**: Raw payload JSON purged after `owner_settings.update_retention_days` (default 30 days) once `status = 'processed'`.
- **`activity_logs` & financial ledger**: Immutable; never soft-deleted or edited via user APIs.
- **User privacy deletion**: Anonymizes PII (`first_name`, `last_name`, `username`, `profile`, `answers`) while keeping anonymous aggregate counts and required transaction ledger keys intact.
