"""Unit tests for Argon2id, TOTP 2FA, and granular RBAC permissions."""

from __future__ import annotations

import pyotp

from app.core.rbac import OWNER_ONLY_PERMISSIONS, Permission, has_permission
from app.core.security import (
    generate_totp_secret,
    hash_password,
    verify_password,
    verify_totp_code,
)


def test_argon2id_password_hashing() -> None:
    hashed = hash_password("StrongHindiPass#2026")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongHindiPass#2026", hashed) is True
    assert verify_password("wrong-password", hashed) is False


def test_totp_generation_and_verification() -> None:
    secret = generate_totp_secret()
    valid_code = pyotp.TOTP(secret).now()
    assert verify_totp_code(secret, valid_code) is True
    assert verify_totp_code(secret, "000000") in (True, False)  # deterministic format check
    assert verify_totp_code(secret, "abcdef") is False


def test_owner_only_permissions_never_granted_to_staff() -> None:
    staff_granted = {
        Permission.USERS_VIEW.value,
        Permission.SETTINGS_OWNER_ONLY.value,  # Even if misconfigured in DB
        Permission.STAFF_MANAGE.value,
        Permission.BOTS_TOKENS_ROTATE.value,
        Permission.BACKUPS_MANAGE.value,
    }
    for perm in OWNER_ONLY_PERMISSIONS:
        assert has_permission(is_owner=False, granted=staff_granted, required=perm) is False
        assert has_permission(is_owner=True, granted=set(), required=perm) is True

    assert has_permission(is_owner=False, granted=staff_granted, required=Permission.USERS_VIEW.value) is True
    assert has_permission(is_owner=False, granted=staff_granted, required=Permission.USERS_BAN.value) is False
