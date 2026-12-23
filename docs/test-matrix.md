# Acceptance Test Matrix & Mobile UI Checklist

## 1. All 22 Mandatory Tests (Master Spec Section 14)

| # | Requirement | Status | Automated Test Coverage |
|---|---|---|---|
| 1 | Only configured owner can access master settings | `TESTED` | `test_owner_auth_and_isolation.py`, `test_m8_hardening.py` |
| 2 | Unauthorized Telegram users cannot execute admin commands | `TESTED` | `test_bot_handlers_and_errors.py` |
| 3 | Staff permissions enforced server-side | `TESTED` | `test_owner_auth_and_isolation.py`, `test_security_and_rbac.py`, `test_m8_hardening.py` |
| 4 | One user's data cannot be accessed through another user's profile or ticket | `TESTED` | `test_m3_forms_support.py` (assigned-only ticket isolation) |
| 5 | Bot tokens never appear in API responses or logs | `TESTED` | `test_bots_and_webhooks.py`, `test_crypto_and_redaction.py`, `test_m8_hardening.py` |
| 6 | Duplicate Telegram update does not duplicate payment/order/delivery/broadcast/form/attempt | `TESTED` | `test_update_idempotency.py`, `test_bots_and_webhooks.py`, `test_m4_education.py`, `test_m5_shop_stars.py` |
| 7 | Payment not successful until valid `successful_payment` update arrives | `TESTED` | `test_m5_shop_stars.py` |
| 8 | `XTR` amount and currency verified server-side | `TESTED` | `test_m5_shop_stars.py` |
| 9 | Successful Stars payment creates exactly one order/entitlement | `TESTED` | `test_m5_shop_stars.py` |
| 10 | Failed delivery can retry without charging again | `TESTED` | `test_m5_shop_stars.py` |
| 11 | Refund state recorded correctly (with entitlement revocation) | `TESTED` | `test_m5_shop_stars.py` |
| 12 | Menu navigation and back/home buttons work | `TESTED` | `test_m2_core_bot.py` |
| 13 | Form validation and submission work | `TESTED` | `test_m3_forms_support.py` |
| 14 | Broadcast respects rate limits and can pause/cancel | `TESTED` | `test_m6_comm_mod.py`, `test_m8_hardening.py` |
| 15 | Force-join checks work only when bot has required access | `TESTED` | `test_m6_comm_mod.py` |
| 16 | Anti-flood and filters respect admin exceptions | `TESTED` | `test_m6_comm_mod.py` |
| 17 | Timed tests enforce duration on the server | `TESTED` | `test_m4_education.py` |
| 18 | Correct answers not leaked before release | `TESTED` | `test_m4_education.py` |
| 19 | Test scoring calculated server-side | `TESTED` | `test_m4_education.py` |
| 20 | Exports contain expected records and do not expose secrets | `TESTED` | `test_m3_forms_support.py`, `test_m4_education.py`, `test_m7_advanced.py`, `test_m8_hardening.py` |
| 21 | Backup can be restored in a test environment | `TESTED` | `test_m7_advanced.py` (SHA-256 verify, tamper rejection, round-trip restore) |
| 22 | Handles Telegram API downtime and temporary errors | `TESTED` | `test_m8_hardening.py` (`DownTelegramVerifier`, `FlakyBroadcastSender` retry) |

## 2. Static & AST Security Audit Results (M8)
- `backend/app`: Zero `eval()`, `exec()`, `shell=True`, `subprocess`, `pickle`, `yaml.load`.
- `backend/app`: Zero raw SQL f-strings or non-`XTR` currencies.
- `frontend/src`: Zero `dangerouslySetInnerHTML`, `innerHTML`, `localStorage` tokens, or `NEXT_PUBLIC_*TOKEN/SECRET`.
- Route AST Audit: **153 routes scanned** — **148 authenticated/RBAC-guarded**, **5 intentionally public/secret-verified** (see `docs/api-reference.md`).

## 3. Android & Mobile-First UI Verification Checklist
> Automated build (`next build`) verified 39/39 routes with 0 TypeScript/compile errors. Live visual testing on a physical Android device remains a manual pre-launch step:
- [ ] Bottom/drawer navigation opens cleanly on 360px width without horizontal scroll.
- [ ] Data tables scroll horizontally inside `.table-wrap` without clipping action buttons.
- [ ] Light and dark theme contrast verified on outdoor brightness.
- [ ] Hindi Devanagari (`Noto Sans Devanagari`) renders legibly in menus, forms, MCQs, and user names.
- [ ] Touch targets for buttons/inputs are ≥ 40px height.
- [ ] Forms submit cleanly with mobile virtual keyboard open.
