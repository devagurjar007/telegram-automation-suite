"""Immutable audit trail service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import redact_secrets
from app.models.system import ActivityLog, StaffUser
from app.repositories.audit_repo import AuditRepository


def _sanitize_details(data: dict[str, Any]) -> dict[str, Any]:
    clean: dict[str, Any] = {}
    for key, value in data.items():
        lk = key.lower()
        if any(bad in lk for bad in ("token", "secret", "password", "api_key")):
            clean[key] = "[REDACTED]"
        elif isinstance(value, str):
            clean[key] = redact_secrets(value)
        elif isinstance(value, dict):
            clean[key] = _sanitize_details(value)
        else:
            clean[key] = value
    return clean


class AuditService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = AuditRepository(session)

    async def log(
        self,
        *,
        action: str,
        target_type: str = "",
        target_id: str = "",
        actor: StaffUser | None = None,
        actor_telegram_id: int | None = None,
        actor_label: str = "system",
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> ActivityLog:
        entry = ActivityLog(
            actor_staff_id=actor.id if actor else None,
            actor_telegram_id=actor_telegram_id
            if actor_telegram_id is not None
            else (actor.telegram_user_id if actor else None),
            actor_label=actor.email if actor else actor_label,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details=_sanitize_details(details or {}),
            ip_address=ip_address,
        )
        return await self.repo.add(entry)
