"""Application configuration with startup validation.

Never logs or exposes secret values in repr/str/API responses.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal
from zoneinfo import ZoneInfo

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Environment
    app_env: Literal["development", "testing", "production"] = "development"
    app_name: str = "Personal Telegram Automation Suite"
    default_timezone: str = "Asia/Kolkata"
    default_language: Literal["en", "hi"] = "en"
    log_level: str = "INFO"
    log_format: Literal["console", "json"] = "console"

    # Immutable primary owner identity (numeric Telegram user ID)
    owner_telegram_id: int = Field(..., gt=0, description="Primary owner numeric Telegram user ID")
    owner_display_name: str = "Owner"
    owner_email: str = "owner@example.com"
    owner_bootstrap_password: SecretStr = Field(default=SecretStr(""))

    # Security & encryption
    app_secret_key: SecretStr = Field(..., min_length=16)
    encryption_key: SecretStr = Field(...)
    session_ttl_seconds: int = Field(default=86400, ge=300, le=2592000)
    cookie_name: str = "tg_owner_session"
    csrf_cookie_name: str = "tg_csrf_token"
    cookie_secure: bool = False
    cors_allowed_origins: str = "http://localhost:3000"

    # Database & Redis
    database_url: str = "postgresql+asyncpg://pguser:pgpass_change_me@localhost:5432/tg_automation"
    redis_url: str = "redis://localhost:6379/0"

    # Telegram bots (optional during initial UI/dev startup)
    control_bot_token: SecretStr = Field(default=SecretStr(""))
    working_bot_token: SecretStr = Field(default=SecretStr(""))
    telegram_mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: str = ""
    telegram_bot_api_url: str = ""

    # File storage
    storage_backend: Literal["local"] = "local"
    local_storage_path: str = "./data/storage"
    max_upload_size_mb: int = Field(default=50, ge=1, le=2000)

    # Optional AI provider (disabled until configured)
    ai_enabled: bool = False
    ai_provider: str = ""
    ai_api_key: SecretStr = Field(default=SecretStr(""))

    # Rate limits
    login_rate_limit_max: int = 10
    login_rate_limit_window_seconds: int = 300

    # Retention
    update_retention_days: int = 30

    @field_validator("default_timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except Exception as exc:
            raise ValueError(f"Invalid timezone: {value}") from exc
        return value

    @field_validator("encryption_key")
    @classmethod
    def validate_encryption_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not raw:
            raise ValueError("ENCRYPTION_KEY must not be empty")
        # Support comma-separated Fernet keys for MultiFernet rotation
        keys = [k.strip() for k in raw.split(",") if k.strip()]
        for k in keys:
            try:
                Fernet(k.encode("utf-8"))
            except Exception as exc:
                raise ValueError(
                    "Invalid ENCRYPTION_KEY: each comma-separated key must be a valid base64 Fernet key"
                ) from exc
        return SecretStr(",".join(keys))

    @model_validator(mode="after")
    def validate_webhook_settings(self) -> Settings:
        if self.telegram_mode == "webhook" and self.app_env == "production":
            if not self.webhook_base_url.startswith("https://"):
                raise ValueError("WEBHOOK_BASE_URL must use https:// when TELEGRAM_MODE=webhook in production")
            if not self.cookie_secure:
                raise ValueError("COOKIE_SECURE must be true in production")
        if self.ai_enabled and not self.ai_api_key.get_secret_value().strip():
            raise ValueError("AI_API_KEY is required when AI_ENABLED=true")
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def encryption_keys_list(self) -> list[str]:
        return [k.strip() for k in self.encryption_key.get_secret_value().split(",") if k.strip()]

    def safe_summary(self) -> dict[str, object]:
        """Non-secret configuration summary for owner diagnostics."""
        return {
            "app_env": self.app_env,
            "app_name": self.app_name,
            "default_timezone": self.default_timezone,
            "default_language": self.default_language,
            "owner_telegram_id": self.owner_telegram_id,
            "telegram_mode": self.telegram_mode,
            "webhook_base_configured": bool(self.webhook_base_url),
            "custom_bot_api_configured": bool(self.telegram_bot_api_url),
            "control_bot_env_configured": bool(self.control_bot_token.get_secret_value().strip()),
            "working_bot_env_configured": bool(self.working_bot_token.get_secret_value().strip()),
            "storage_backend": self.storage_backend,
            "max_upload_size_mb": self.max_upload_size_mb,
            "ai_enabled": self.ai_enabled,
            "cookie_secure": self.cookie_secure,
            "update_retention_days": self.update_retention_days,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
