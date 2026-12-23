# Telegram Bot API Capabilities & Limitations Report

Verified against official Telegram Bot API documentation (through **Bot API 9.4**, Nov 2026 updates).

| Feature / Area | Official Support & Exact Limit | Mitigation / Alternative in This System |
|---|---|---|
| **Initiating private chats** | Bots cannot initiate DMs to users who never started the bot or blocked it. | Broadcasts target only started, unblocked users; `403` errors mark `is_blocked=true`. |
| **Reading private messages** | Bots cannot read arbitrary user-to-user chats or other bots' chats. | Only direct bot interactions and permitted group updates are processed. |
| **Button colors & custom emoji** | Bot API 9.4 supports `style` (`primary`, `success`, `danger`, default) and `icon_custom_emoji_id` (requires owner Telegram Premium). | Menu Builder exposes only official preset styles and checks Premium gracefully. |
| **Forum Topics support inbox** | Supported in supergroups with Topics enabled (`can_manage_topics`) and in private chats via `createForumTopic` (Bot API 9.4, if enabled in `@BotFather`). | Primary Forum supergroup mode + single-owner DM fallback; deduplicated `user_id ↔ thread_id`. |
| **Telegram Stars (`XTR`)** | Digital goods/services **must** use `currency="XTR"`, empty `provider_token`, 1 `LabeledPrice`. `pre_checkout_query` must be answered within **10 seconds**. Refunds use `refundStarPayment`. `/paysupport` is mandatory. | Fast-path `pre_checkout_query` validation; idempotent fulfilment strictly on `successful_payment` with unique `telegram_payment_charge_id`. |
| **Stars subscriptions** | `createInvoiceLink` `subscription_period` currently allows **`2592000`s (30 days)** only (max 10,000 Stars; channel invite subscriptions max 2,500 Stars). Test DC uses 60s or 300s. | Use native 30-day subscriptions where matched; use one-time `XTR` + expiry + renewal reminders for custom durations. |
| **File size caps** | Hosted Bot API: **20 MB download** (`getFile`), **50 MB upload** (photos 10 MB), **20 MB URL fetch**. | Stream uploads, validate caps before sending, support optional `TELEGRAM_BOT_API_URL` for a local Bot API server (2 GB) later. |
| **`file_id` portability** | `file_id` is unique **per bot** and cannot be reused across different bots. | Canonical `file_assets` table + per-bot `file_id` cache table. |
| **Content protection** | `protect_content=true` blocks forwarding/saving in Telegram, **not** screenshots or external recording. | Disclose clearly to owner and buyers. |
| **Message deletion** | `deleteMessage` works only for messages **< 48 hours old** with known `message_id`. No bulk "clear history" API exists. | Track bot `message_id`s; `/clearchat` deletes tracked messages under 48h and reports skipped older ones. |
| **Rate limits & broadcasts** | ~1 msg/sec per chat, 20 msg/min per group, ~30 msg/sec bulk (free). Exceeding returns `429` with `retry_after`. Paid broadcasts (1,000/s) require 100k Stars + 100k MAU. | Centralized Redis token bucket + per-chat pacing + `RetryAfter` backoff. |
| **Read/delivery receipts** | Bot API does **not** expose user read or device-delivery receipts. | Report only observable API states: `sent`, `failed`, `blocked`, `skipped`. |
| **Force-join & moderation** | `getChatMember`, delete, restrict/mute require bot admin permissions in the target chat. | Check actual bot permissions and show diagnostic warnings when missing. |
| **Update retention** | Unfetched updates expire after **24 hours**. | Persist updates in `telegram_updates` immediately on webhook receipt before returning `200 OK`. |
| **Userbots / MTProto** | Unofficial user-account automation risks permanent bans. | Strictly forbidden; official Bot API only. |
