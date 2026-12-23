"""Milestone 6 services: Broadcast engine (rate-limit, RetryAfter, pause/resume/cancel, opt-out), Scheduler, and Moderation Filters (incl. Force-Join perm checks & Admin exemptions)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.comm_mod import (
    Broadcast,
    BroadcastRecipient,
    ModerationEvent,
    ModerationFilter,
    ScheduledJob,
)
from app.models.users import TelegramUser, UserPreferences, UserTag, UserTagAssignment

logger = logging.getLogger(__name__)
URL_RE = re.compile(r"(https?://\S+|t\.me/\S+|www\.\S+)", re.IGNORECASE)


class BroadcastSender(Protocol):
    """Pluggable sender returning status: 'sent', 'blocked' (403), or raising RetryAfter/Exception."""

    async def send(self, bot_id: int, telegram_user_id: int, text: str) -> str: ...


class FloodControlError(Exception):
    def __init__(self, retry_after_seconds: int = 1) -> None:
        super().__init__(f"RetryAfter {retry_after_seconds}s")
        self.retry_after = retry_after_seconds


class MembershipChecker(Protocol):
    """Checks force-join membership; returns (is_member, permission_error_or_None)."""

    async def check_member(
        self, bot_id: int, channel_chat_id: int, telegram_user_id: int
    ) -> tuple[bool, str | None]: ...


def detect_script_ratio(text: str, script: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return 0.0
    if script == "devanagari":
        hits = sum(1 for ch in letters if "\u0900" <= ch <= "\u097F")
    elif script == "latin":
        hits = sum(1 for ch in letters if ("a" <= ch.lower() <= "z"))
    elif script == "cyrillic":
        hits = sum(1 for ch in letters if "\u0400" <= ch <= "\u04FF")
    else:
        return 0.0
    return hits / len(letters)


class BroadcastService:
    def __init__(self, session: AsyncSession, sender: BroadcastSender | None = None) -> None:
        self.session = session
        self.sender = sender

    async def snapshot_recipients(self, broadcast: Broadcast) -> int:
        """Build deduplicated recipient snapshot respecting opt-in, blocked, banned, and exclusions."""
        filters = broadcast.segment_filters or {}
        excluded = {int(x) for x in (broadcast.excluded_user_ids or [])}
        stmt = (
            select(TelegramUser, UserPreferences)
            .outerjoin(UserPreferences, UserPreferences.user_id == TelegramUser.id)
            .where(
                TelegramUser.bot_id == broadcast.bot_id,
                TelegramUser.deleted_at.is_(None),
            )
        )
        tag_slugs = filters.get("tag_slugs") or []
        if tag_slugs:
            stmt = (
                stmt.join(UserTagAssignment, UserTagAssignment.user_id == TelegramUser.id)
                .join(UserTag, UserTag.id == UserTagAssignment.tag_id)
                .where(UserTag.slug.in_(tag_slugs))
            )
        rows = (await self.session.execute(stmt)).all()
        existing = {
            int(r[0])
            for r in (
                await self.session.execute(
                    select(BroadcastRecipient.telegram_user_id).where(
                        BroadcastRecipient.broadcast_id == broadcast.id
                    )
                )
            ).all()
        }
        seen = set(existing)
        added = 0
        skipped = 0
        for user, prefs in rows:
            uid = int(user.telegram_user_id)
            if uid in seen:
                continue
            seen.add(uid)
            if uid in excluded or user.is_banned or user.is_blocked:
                skipped += 1
                continue
            if prefs is not None and not prefs.broadcast_opt_in:
                skipped += 1
                continue
            lang = filters.get("language", "any")
            if lang != "any" and not (user.language_code or "").lower().startswith(lang):
                skipped += 1
                continue
            self.session.add(
                BroadcastRecipient(
                    broadcast_id=broadcast.id,
                    telegram_user_id=uid,
                    status="pending",
                )
            )
            added += 1

        broadcast.total_recipients = len(existing) + added
        broadcast.skipped_count = skipped
        await self.session.commit()
        return added

    async def run_broadcast(
        self,
        broadcast: Broadcast,
        *,
        max_batch: int | None = None,
        sleep_between: bool = False,
    ) -> Broadcast:
        """Process pending recipients respecting status (pause/cancel), rate limits, and RetryAfter."""
        if broadcast.status in ("cancelled", "completed"):
            return broadcast
        if broadcast.total_recipients == 0:
            await self.snapshot_recipients(broadcast)

        broadcast.status = "running"
        broadcast.started_at = broadcast.started_at or utcnow()
        await self.session.commit()

        mps = max(1, min(int(broadcast.messages_per_second), 28))  # Safe ceiling under ~30/s free tier
        delay = 1.0 / mps

        stmt = (
            select(BroadcastRecipient)
            .where(
                BroadcastRecipient.broadcast_id == broadcast.id,
                BroadcastRecipient.status == "pending",
            )
            .order_by(BroadcastRecipient.id.asc())
        )
        if max_batch is not None:
            stmt = stmt.limit(max_batch)
        recipients = list((await self.session.execute(stmt)).scalars().all())

        for rec in recipients:
            # Check DB status with scalar query so uncommitted counters are preserved
            live_status = (
                await self.session.execute(
                    select(Broadcast.status).where(Broadcast.id == broadcast.id)
                )
            ).scalar_one_or_none()
            if live_status in ("paused", "cancelled"):
                broadcast.status = live_status
                return broadcast

            rec.attempts += 1
            if self.sender is None:
                rec.status = "skipped"
                broadcast.skipped_count += 1
                await self.session.flush()
                continue

            try:
                outcome = await self.sender.send(broadcast.bot_id, int(rec.telegram_user_id), broadcast.message_text)
                if outcome == "blocked":
                    rec.status = "blocked"
                    broadcast.blocked_count += 1
                    u = (
                        await self.session.execute(
                            select(TelegramUser).where(
                                TelegramUser.bot_id == broadcast.bot_id,
                                TelegramUser.telegram_user_id == rec.telegram_user_id,
                            )
                        )
                    ).scalar_one_or_none()
                    if u:
                        u.is_blocked = True
                else:
                    rec.status = "sent"
                    rec.sent_at = utcnow()
                    broadcast.sent_count += 1
            except FloodControlError as exc:
                rec.status = "failed"
                rec.error_message = f"Rate limited (retry_after={exc.retry_after}s)"
                broadcast.failed_count += 1
                if sleep_between:
                    await asyncio.sleep(min(exc.retry_after, 5))
            except Exception as exc:
                rec.status = "failed"
                rec.error_message = str(exc)[:500]
                broadcast.failed_count += 1

            await self.session.commit()
            if sleep_between:
                await asyncio.sleep(delay)

        # Check remaining pending
        remaining = (
            await self.session.execute(
                select(BroadcastRecipient.id).where(
                    BroadcastRecipient.broadcast_id == broadcast.id,
                    BroadcastRecipient.status == "pending",
                ).limit(1)
            )
        ).first()
        if remaining is None and broadcast.status == "running":
            broadcast.status = "completed"
            broadcast.finished_at = utcnow()
        await self.session.commit()
        return broadcast


class ModerationService:
    """Evaluates chat moderation rules with strict owner/admin/whitelist exemptions."""

    def __init__(self, session: AsyncSession, owner_telegram_id: int) -> None:
        self.session = session
        self.owner_telegram_id = int(owner_telegram_id)
        self._flood_buckets: dict[tuple[int, int], deque[float]] = defaultdict(deque)
        self._last_texts: dict[tuple[int, int], str] = {}

    async def evaluate_message(
        self,
        *,
        bot_id: int,
        chat_id: int | None,
        telegram_user_id: int,
        text: str,
        has_media: bool = False,
        is_admin: bool = False,
    ) -> dict[str, Any]:
        """Returns {'allowed': bool, 'action': str|None, 'filter_type': str|None, 'notice': str|None}."""
        # Strict owner/admin exemption (Mandatory Test #16)
        if int(telegram_user_id) == self.owner_telegram_id or is_admin:
            return {"allowed": True, "action": None, "filter_type": None, "notice": None, "exempt": True}

        stmt = select(ModerationFilter).where(
            ModerationFilter.bot_id == bot_id,
            ModerationFilter.is_enabled.is_(True),
        )
        filters = list((await self.session.execute(stmt)).scalars().all())

        for flt in filters:
            if flt.chat_id is not None and chat_id is not None and int(flt.chat_id) != int(chat_id):
                continue
            if int(telegram_user_id) in {int(x) for x in (flt.whitelist_user_ids or [])}:
                continue

            cfg = flt.config or {}
            triggered_reason: str | None = None

            if flt.filter_type == "anti_link" and text:
                allowlist = [d.lower() for d in cfg.get("allowlist", [])]
                matches = URL_RE.findall(text)
                for url in matches:
                    if not any(allowed in url.lower() for allowed in allowlist):
                        triggered_reason = f"Disallowed link: {url}"
                        break

            elif flt.filter_type == "restricted_words" and text:
                lower = text.lower()
                for w in cfg.get("words", []):
                    if w.strip() and w.strip().lower() in lower:
                        triggered_reason = f"Restricted word: {w}"
                        break

            elif flt.filter_type == "media_filter" and has_media:
                triggered_reason = "Media attachments are restricted in this chat."

            elif flt.filter_type == "anti_flood":
                max_msgs = int(cfg.get("max_messages", 5))
                window_s = int(cfg.get("window_seconds", 10))
                key = (chat_id or bot_id, int(telegram_user_id))
                now = time.time()
                dq = self._flood_buckets[key]
                while dq and dq[0] < now - window_s:
                    dq.popleft()
                dq.append(now)
                if len(dq) > max_msgs:
                    triggered_reason = f"Flood limit exceeded ({max_msgs} msgs / {window_s}s)"

            elif flt.filter_type == "duplicate_message" and text.strip():
                key = (chat_id or bot_id, int(telegram_user_id))
                norm = text.strip().lower()
                if self._last_texts.get(key) == norm:
                    triggered_reason = "Duplicate consecutive message"
                else:
                    self._last_texts[key] = norm

            elif flt.filter_type == "script_filter" and text.strip():
                blocked_script = str(cfg.get("blocked_script", "cyrillic")).lower()
                threshold = float(cfg.get("confidence_threshold", 0.6))
                ratio = detect_script_ratio(text, blocked_script)
                if ratio >= threshold:
                    triggered_reason = f"Script '{blocked_script}' exceeded threshold ({ratio:.2f} >= {threshold})"

            if triggered_reason:
                self.session.add(
                    ModerationEvent(
                        bot_id=bot_id,
                        chat_id=chat_id,
                        telegram_user_id=int(telegram_user_id),
                        filter_type=flt.filter_type,
                        action_taken=flt.action,
                        reason=triggered_reason[:400],
                        message_excerpt=(text or "[media]")[:255],
                        created_at=utcnow(),
                    )
                )
                await self.session.commit()
                return {
                    "allowed": flt.action in ("log", "warn"),
                    "action": flt.action,
                    "filter_type": flt.filter_type,
                    "reason": triggered_reason,
                    "notice": flt.user_notice,
                }

        return {"allowed": True, "action": None, "filter_type": None, "notice": None}

    async def check_force_join(
        self,
        *,
        bot_id: int,
        channel_chat_id: int,
        telegram_user_id: int,
        checker: MembershipChecker | None,
    ) -> dict[str, Any]:
        """Verify required channel membership ONLY when bot has access; report errors honestly (#15)."""
        if int(telegram_user_id) == self.owner_telegram_id:
            return {"allowed": True, "status": "owner_exempt", "error": None}
        if checker is None:
            return {
                "allowed": True,
                "status": "checker_unavailable",
                "error": "Membership checker not configured; refusing to falsely block user.",
            }
        is_member, perm_error = await checker.check_member(bot_id, channel_chat_id, telegram_user_id)
        if perm_error:
            return {"allowed": True, "status": "bot_missing_permissions", "error": perm_error}
        return {"allowed": is_member, "status": "member" if is_member else "not_joined", "error": None}


def advance_next_run(job: ScheduledJob) -> None:
    if job.recurrence == "daily":
        job.next_run_at = job.next_run_at + timedelta(days=1)
    elif job.recurrence == "weekly":
        job.next_run_at = job.next_run_at + timedelta(days=7)
    else:
        job.status = "completed"
