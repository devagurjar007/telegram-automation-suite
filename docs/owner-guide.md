# Owner User Guide

Personal, single-owner **Telegram Automation & Education Management Suite**. Built for one immutable primary owner (`OWNER_TELEGRAM_ID`) controlling one or more personal bots.

> **Scope note:** This Phase 1 guide covers local operation and dashboard workflows. Deployment/hosting procedures are deferred to a separate future phase.

## 1. Bot Architecture
- **Owner Control Bot (`role="control"`)**: Private command bot exclusively for the primary owner (`OWNER_TELEGRAM_ID`). Generates single-use 5-minute `/login` dashboard tokens and receives critical alerts.
- **Working Bot(s) (`role="working"`)**: Student/customer-facing bots connected via `@BotFather` tokens. Supports multiple personal bots in the **Connected Bots** registry.

## 2. Signing Into the Dashboard
- **Password login**: Use your configured owner email and Argon2id password on `/login`.
- **Optional TOTP 2FA**: Enable an authenticator app from `/settings`.
- **Control Bot magic link**: Send `/login` to your Owner Control Bot to receive a single-use 5-minute dashboard token.
- All mutating API requests require both an `HttpOnly` session cookie and the matching `X-CSRF-Token` header (attached automatically by the dashboard).

## 3. Core Modules (35 Live Pages)
| Area | Pages | Key Bot Commands |
|---|---|---|
| Home & Bots | Overview (`/`), Connected Bots (`/bots`), Bot Settings (`/bot-settings`) | `/start`, `/help`, `/login` (control bot) |
| Bot Builder | Welcome Messages, Menu Builder (Bot API 9.4 `style` colors: `primary`/`success`/`danger`), Templates, Auto-Replies, Workflows | Nested inline menus, Back/Home buttons |
| Forms & Support | Form Builder, Student Registration, Support Inbox (1:1 Forum Topic + DM fallback) | `/form <slug>`, `/cancel`, `/support` |
| Education & Quizzes | Courses, Curriculum, Question Bank, MCQ Import (CSV/XLSX/JSON), Quiz Builder, Test Series, Test Results, File Manager | `/courses`, `/mycourses`, `/tests` |
| Digital Shop (Stars `XTR`) | Digital Shop, Products & Categories, Orders & Fulfilment, Stars Ledger & Refunds, Referrals & Coupons | `/shop`, `/paysupport`, `/terms` |
| Communication & Moderation | Broadcast (≤28 msg/s), Scheduled Messages (`Asia/Kolkata`), Filters & Moderation, Tags & Segments | `/unsubscribe`, `/optout`, `/subscribe` |
| System (Owner-Only highlighted) | Analytics & Reports, **Staff & Permissions**, Activity Logs, **Backup & Restore**, **Integrations / AI**, **General Settings**, Help & Diagnostics | — |

## 4. Key Safety Rules
- **Payments strictly use Telegram Stars (`XTR`)**: `provider_token=""`, server-side `pre_checkout_query` validation, idempotent `successful_payment` via unique `telegram_payment_charge_id`, official `refundStarPayment` refunds.
- **Hindi Devanagari & Exports**: CSV exports use UTF-8 with BOM (`utf-8-sig`) so Excel opens Devanagari text cleanly; XLSX exports are generated via `openpyxl`.
- **Optional AI Assistant**: Disabled by default until `AI_ENABLED=true` and `AI_API_KEY` are configured. Hard-blocked from autonomous refunds, bans, price changes, paid access grants, and mass broadcasts.
- **Backups**: Owner-only JSON configuration backups never export bot tokens, encrypted secrets, webhook secrets, or password hashes. Every archive is verified with SHA-256 before restoring.

## 5. Staff Accounts & RBAC
Create limited staff accounts from `/staff` using built-in roles: `support_agent`, `content_manager`, `test_manager`, and `moderator`.
- Primary owner permissions (`settings.owner_only`, `staff.manage`, `bots.tokens.rotate`, `backups.manage`) can **never** be assigned to staff roles.
- Support Agents only see tickets assigned to them.
