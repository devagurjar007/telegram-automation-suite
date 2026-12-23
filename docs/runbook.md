# Operational Runbook

## 1. Routine Checks
- **Daily**: Review `/diagnostics` (DB, Redis, active bots, milestone health) and `/orders` for any `paid` orders with `fulfilment_status=failed`.
- **Weekly**: Review `/activity-logs` for unexpected logins/RBAC changes, `/stars-transactions` for refund reconciliation, and trigger a JSON backup from `/backups`.
- **Monthly**: Verify at least one recent backup with **Verify** (SHA-256 integrity check) and test restore in a non-production database.

## 2. Token & Secret Rotation
### Rotate a Bot Token
1. Revoke/regenerate the token in `@BotFather`.
2. Open `/bots` as the primary owner and use **Rotate Token**.
3. Confirm status returns `active` and old token is no longer referenced in logs.

### Rotate `ENCRYPTION_KEY` (MultiFernet)
1. Generate a new Fernet key:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
2. Prepend the new key to `ENCRYPTION_KEY` as comma-separated `<new_key>,<old_key>`.
3. Restart backend so `SecretCipher` (`MultiFernet`) encrypts new values with `<new_key>` while still decrypting existing values with `<old_key>`.
4. Re-save encrypted fields (bot tokens / TOTP secrets) and then remove `<old_key>` once all rows are re-encrypted.

## 3. Backup & Restore Procedure
1. **Create**: Owner navigates to `/backups` → **Create JSON backup** (`POST /api/v1/backups`). Exports non-secret config only (`secrets_included: false`) and records SHA-256 checksum.
2. **Verify**: Click **Verify** (`POST /api/v1/backups/{id}/verify-restore?restore_data=false`) to confirm file presence and SHA-256 integrity.
3. **Restore**: Click **Verify & Restore** (`restore_data=true`) to idempotently restore missing or soft-deleted tags, templates, segments, coupons, and owner preferences.
4. **Post-restore**: Bot tokens must be re-entered manually via `/bots` because backups intentionally never store secrets.

## 4. Failed Stars Delivery Recovery
1. Filter `/orders` by `payment_status=paid` and `fulfilment_status=failed`.
2. Check `delivery_error` message.
3. Click **Retry delivery** (`POST /api/v1/orders/{id}/retry-delivery`). Never charge the buyer twice.
4. If unrecoverable, issue an official Stars refund from `/stars-transactions` (`refundStarPayment`) which automatically records `PaymentRefund` and revokes entitlements.

## 5. Incident Response Checklist
- **Suspected credential exposure**: Rotate `APP_SECRET_KEY` (invalidates sessions), rotate affected bot token in `@BotFather`, rotate `ENCRYPTION_KEY` if compromised, inspect `/activity-logs`.
- **Telegram API outage**: Leave polling/webhook active; broadcasts record temporary `failed` entries safely without duplicating `sent` messages. Retry failed recipients once `/diagnostics` recovers.
- **Uncontrolled workflow loop**: Archive or disable the workflow in `/workflows`. Built-in visited-set cycle detection and `max_steps` stop runaway executions automatically (`status="loop_stopped"`).

## 6. Database Migrations (Local)
```bash
cd backend
.venv/bin/alembic upgrade head
.venv/bin/alembic current
```
Current migration chain: `0001_m1_foundation → 0002_m2_core_bot → 0003_m3_forms_support → 0004_m4_education → 0005_m5_shop_stars → 0006_m6_comm_mod → 0007_m7_advanced`.
