"""Secret encryption at rest using MultiFernet (AES-128-CBC + HMAC-SHA256) with rotation support."""

from __future__ import annotations

import re

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

TELEGRAM_TOKEN_RE = re.compile(r"^\d{6,14}:[A-Za-z0-9_-]{30,}$")


class SecretCipher:
    """Encrypts/decrypts bot tokens, webhook secrets, TOTP secrets, and API keys."""

    def __init__(self, keys: list[str]) -> None:
        if not keys:
            raise ValueError("At least one Fernet encryption key is required")
        self._fernet = MultiFernet([Fernet(k.encode("utf-8")) for k in keys])

    def encrypt(self, plaintext: str) -> str:
        if not plaintext:
            raise ValueError("Cannot encrypt empty secret")
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("Failed to decrypt secret (invalid key or corrupted ciphertext)") from exc

    def rotate(self, ciphertext: str) -> str:
        """Re-encrypt ciphertext using the primary (first) key."""
        return self._fernet.rotate(ciphertext.encode("utf-8")).decode("utf-8")


def mask_bot_token(token: str) -> str:
    """Return a non-sensitive masked preview of a Telegram bot token."""
    if not token:
        return ""
    if ":" in token:
        bot_id, secret = token.split(":", 1)
        tail = secret[-4:] if len(secret) >= 4 else "****"
        return f"{bot_id}:{'*' * 8}{tail}"
    return "****"


def validate_telegram_token_format(token: str) -> bool:
    """Check token syntax without logging or returning the token."""
    return bool(TELEGRAM_TOKEN_RE.match(token.strip()))
