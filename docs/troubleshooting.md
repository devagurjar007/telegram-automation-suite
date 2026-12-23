# Troubleshooting Guide

## 1. Bot & Webhook Issues
- **Bot token rejected during registration**: Confirm the token came from `@BotFather` in `<digits>:<secret>` format and that Telegram Bot API is reachable. Errors never print raw tokens.
- **Webhook returns `401` / `403`**: Verify the incoming `X-Telegram-Bot-Api-Secret-Token` header matches the bot's configured webhook secret (checked using constant-time comparison).
- **Duplicate updates or double replies**: Check `telegram_updates` table — `(bot_id, update_id)` uniqueness prevents reprocessing. Verify two processes aren't running polling simultaneously for the same bot token.
- **Polling vs Webhook conflict**: Never run polling and webhook simultaneously for the same bot. Switch modes in `/bots`.

## 2. Support Inbox & Forum Topics
- **Forum Topic not created**: Telegram requires private-chat forum topics or a supergroup with Topics enabled where the bot has admin permission (`Manage Topics`). When unavailable, messages fall back cleanly to the dashboard DM inbox.
- **Support Agent sees empty inbox**: Expected behavior — Support Agents only see tickets explicitly assigned to them.

## 3. Broadcasts, Moderation & Force-Join
- **Broadcast shows `failed` count**: Temporary Telegram API errors (`502`, timeouts, or `FloodControlError`/`RetryAfter`). Use **Retry failed** after cooldown; already-`sent` recipients are skipped automatically.
- **Broadcast skips users**: Users marked `is_blocked=true` (returned HTTP 403), `is_banned=true`, or `broadcast_opt_in=false` (`/unsubscribe`) are intentionally excluded.
- **Force-join verification reports permission error**: Telegram Bot API only allows checking membership when the bot is an admin of the target channel/group. The system reports permission errors honestly rather than falsely blocking users.
- **Hindi Devanagari messages flagged by script filter**: Confirm the filter targets the intended script (e.g., `cyrillic`) with a reasonable `confidence_threshold` (default `0.6`).

## 4. Digital Shop & Telegram Stars (`XTR`)
- **Invoice fails to open**: Confirm `currency="XTR"`, `provider_token=""`, and `LabeledPrice` contains a single positive integer amount.
- **Order stuck in `payment_status=paid`, `fulfilment_status=failed`**: Do **not** ask the buyer to pay again. Open `/orders` and click **Retry delivery**; unique redeem codes are never double-issued.
- **Refund button fails**: Verify the transaction has a valid `telegram_payment_charge_id` and was not already refunded.

## 5. Education & CSV Exports
- **Devanagari text garbled in Excel**: Re-export from the dashboard — endpoints write UTF-8-BOM (`utf-8-sig`). Import using UTF-8 if using an older spreadsheet tool.
- **Timed quiz submitted automatically**: Server-side timers enforce `duration_minutes` strictly even if the client clock is modified.
- **Correct answers missing**: Answer keys stay hidden until the test's release policy permits viewing.

## 6. Backups & AI
- **Checksum mismatch on restore**: Archive bytes were altered or truncated after export. Do not restore corrupted archives; pick a verified backup.
- **AI returns `status="disabled"`**: Expected until `AI_ENABLED=true` and `AI_API_KEY` are configured in server env.
- **AI returns `status="blocked"`**: Working as designed — refunds, bans, price changes, paid access grants, and mass broadcasts require human approval.

## 7. Local Environment Notes
- Automated test suite runs on `aiosqlite` so it works without external services.
- When running against PostgreSQL 16 + Redis 7 via `docker-compose.yml`, verify both services are healthy via `/api/v1/health/ready` and `/diagnostics`.
