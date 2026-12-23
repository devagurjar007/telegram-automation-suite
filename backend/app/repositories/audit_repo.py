"""Audit log repository."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.system import ActivityLog


class AuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, entry: ActivityLog) -> ActivityLog:
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def list_logs(
        self,
        *,
        action: str | None = None,
        actor_label: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ActivityLog], int]:
        stmt = select(ActivityLog)
        count_stmt = select(func.count(ActivityLog.id))
        if action:
            stmt = stmt.where(ActivityLog.action == action)
            count_stmt = count_stmt.where(ActivityLog.action == action)
        if actor_label:
            pattern = f"%{actor_label}%"
            stmt = stmt.where(ActivityLog.actor_label.ilike(pattern))
            count_stmt = count_stmt.where(ActivityLog.actor_label.ilike(pattern))

        total = int((await self.session.execute(count_stmt)).scalar_one())
        rows = (
            await self.session.execute(
                stmt.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars().all()
        return list(rows), total
