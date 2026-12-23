"""Unit tests for MultiFernet encryption, key rotation, token masking, and log redaction."""

from __future__ import annotations

import logging

import pytest
from cryptography.fernet import Fernet

from app.core.crypto import SecretCipher, mask_bot_token, validate_telegram_token_format
from app.core.logging import SecretRedactionFilter, redact_secrets

SAMPLE_TOKEN = "7123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_extra"


def test_encrypt_decrypt_roundtrip_and_rotation() -> None:
    key1 = Fernet.generate_key().decode()
    key2 = Fernet.generate_key().decode()

    cipher1 = SecretCipher([key1])
    encrypted = cipher1.encrypt(SAMPLE_TOKEN)
    assert SAMPLE_TOKEN not in encrypted
    assert cipher1.decrypt(encrypted) == SAMPLE_TOKEN

    # Rotate to key2 as primary
    cipher_multi = SecretCipher([key2, key1])
    assert cipher_multi.decrypt(encrypted) == SAMPLE_TOKEN
    rotated = cipher_multi.rotate(encrypted)

    cipher2_only = SecretCipher([key2])
    assert cipher2_only.decrypt(rotated) == SAMPLE_TOKEN

    # Wrong key fails cleanly
    wrong = SecretCipher([Fernet.generate_key().decode()])
    with pytest.raises(ValueError):
        wrong.decrypt(rotated)


def test_token_masking_and_format_validation() -> None:
    masked = mask_bot_token(SAMPLE_TOKEN)
    assert masked.startswith("7123456789:")
    assert SAMPLE_TOKEN not in masked
    assert "AAHdq" not in masked
    assert validate_telegram_token_format(SAMPLE_TOKEN) is True
    assert validate_telegram_token_format("not-a-token") is False


def test_log_redaction_strips_bot_tokens_and_secrets() -> None:
    msg = (
        f"Failed calling https://api.telegram.org/bot{SAMPLE_TOKEN}/getMe "
        "with Bearer super_secret_jwt_123 password=my_password"
    )
    cleaned = redact_secrets(msg)
    assert SAMPLE_TOKEN not in cleaned
    assert "super_secret_jwt_123" not in cleaned
    assert "my_password" not in cleaned
    assert "[REDACTED_BOT_TOKEN]" in cleaned

    record = logging.LogRecord("test", logging.ERROR, "", 1, "Token leak %s", (SAMPLE_TOKEN,), None)
    assert SecretRedactionFilter().filter(record) is True
    assert SAMPLE_TOKEN not in str(record.msg)
