"""Milestone 7 integration tests: Workflows & loop guards, Referrals anti-abuse, Coupons, Guarded AI, Unified Analytics, and Mandatory Test #21 (Backup & Restore round-trip)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.core.crypto import SecretCipher
from app.models.advanced import AIUsageLog, AutomationWorkflow, Coupon
from app.models.core_bot import MessageTemplate, UserSegment
from app.models.users import UserTag
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.advanced_service import (
    AIService,
    BackupService,
    CouponService,
    ReferralService,
    WorkflowService,
    get_advanced_analytics,
)
from app.services.bot_service import BotService
from app.storage.adapter import LocalDiskStorageAdapter
from tests.conftest import FakeTelegramVerifier


@pytest.mark.asyncio
async def test_m7_workflows_referrals_coupons_ai_analytics_and_backup_restore(
    db_session: AsyncSession,
    test_settings: Settings,
    test_cipher: SecretCipher,
    tmp_path: Path,
) -> None:
    owner = await StaffRepository(db_session).get_primary_owner()
    assert owner is not None

    bot_token_raw = "987654321:TEST_SUPER_SECRET_BOT_TOKEN_XYZ"
    bot = await BotService(
        db_session, test_settings, test_cipher, verifier=FakeTelegramVerifier()
    ).register_bot(
        BotCreateRequest(
            name="M7 Working Bot",
            role="working",
            bot_token=bot_token_raw,
            mode="polling",
        ),
        actor=owner,
    )

    # 1. Workflows: safe predefined nodes, dry-run trace, and loop stop protection
    wf_svc = WorkflowService(db_session)
    wf = AutomationWorkflow(
        bot_id=bot.id,
        name="Loop Guard Test",
        trigger_type="start",
        max_steps=5,
        is_enabled=True,
    )
    db_session.add(wf)
    await db_session.flush()

    await wf_svc.replace_nodes(
        wf,
        [
            {
                "node_key": "a",
                "node_type": "send_message",
                "config": {"text": "Step A"},
                "next_node_key": "b",
                "order_index": 0,
            },
            {
                "node_key": "b",
                "node_type": "send_message",
                "config": {"text": "Step B loops to A"},
                "next_node_key": "a",
                "order_index": 1,
            },
        ],
    )
    with pytest.raises(ValueError, match="Unsupported node_type"):
        await wf_svc.replace_nodes(
            wf, [{"node_key": "bad", "node_type": "exec_python", "config": {}}]
        )

    exe = await wf_svc.execute_workflow(wf, telegram_user_id=777001, dry_run=True)
    assert exe.status == "loop_stopped"
    assert exe.steps_executed == 2
    assert exe.is_dry_run is True
    assert any("Cycle detected" in str(step.get("reason", "")) for step in exe.trace)

    # 2. Referrals: self-referral & duplicate attribution blocked
    ref_svc = ReferralService(db_session)
    with pytest.raises(ValueError, match="Self-referral"):
        await ref_svc.record_referral(
            bot_id=bot.id,
            referral_code="REF123",
            inviter_user_id=555,
            invited_user_id=555,
        )
    ref = await ref_svc.record_referral(
        bot_id=bot.id,
        referral_code="REF123",
        inviter_user_id=555,
        invited_user_id=666,
    )
    assert ref.status == "pending"
    with pytest.raises(ValueError, match="already been attributed"):
        await ref_svc.record_referral(
            bot_id=bot.id,
            referral_code="REF999",
            inviter_user_id=556,
            invited_user_id=666,
        )

    # 3. Coupons: expiry, max_uses, one_per_user, and valid XTR discount
    cp_svc = CouponService(db_session)
    active_cp = Coupon(
        code="EXAM50",
        discount_type="stars_off",
        discount_stars=50,
        max_uses=2,
        one_per_user=True,
        expires_at=datetime.now(UTC) + timedelta(days=5),
        is_enabled=True,
    )
    expired_cp = Coupon(
        code="OLD10",
        discount_type="stars_off",
        discount_stars=10,
        expires_at=datetime.now(UTC) - timedelta(days=1),
        is_enabled=True,
    )
    db_session.add_all([active_cp, expired_cp])
    await db_session.flush()

    with pytest.raises(ValueError, match="expired"):
        await cp_svc.validate_and_redeem(code="OLD10", telegram_user_id=666, price_stars=200)

    redeemed = await cp_svc.validate_and_redeem(
        code="exam50", telegram_user_id=666, price_stars=200, order_ref="ORD-1"
    )
    assert redeemed["discount_stars"] == 50
    assert redeemed["final_stars"] == 150
    assert redeemed["redeemed"] is True

    with pytest.raises(ValueError, match="already used"):
        await cp_svc.validate_and_redeem(code="EXAM50", telegram_user_id=666, price_stars=200)

    # Second distinct user succeeds and hits max_uses=2
    redeemed2 = await cp_svc.validate_and_redeem(code="EXAM50", telegram_user_id=667, price_stars=40)
    assert redeemed2["final_stars"] == 0  # clamped cleanly

    with pytest.raises(ValueError, match="limit reached"):
        await cp_svc.validate_and_redeem(code="EXAM50", telegram_user_id=668, price_stars=200)

    # 4. Guarded AI: disabled by default + sensitive autonomous action blocked & logged
    db_session.add(
        MessageTemplate(
            slug="exam-help",
            name="Exam Help",
            language="en",
            text="Complete the exam registration form using /form register.",
            is_enabled=True,
        )
    )
    await db_session.flush()

    ai_svc = AIService(db_session, test_settings, provider=None)
    assert ai_svc.is_configured is False

    blocked = await ai_svc.run_assisted_task(task_type="refund", prompt="Refund order ORD-1 automatically")
    assert blocked["allowed"] is False
    assert blocked["status"] == "blocked"

    disabled_res = await ai_svc.run_assisted_task(
        task_type="draft_reply", prompt="Help student with exam registration"
    )
    assert disabled_res["allowed"] is False
    assert disabled_res["status"] == "disabled"
    assert "template:exam-help" in disabled_res["citations"]

    logs = (await db_session.execute(select(AIUsageLog))).scalars().all()
    assert len(logs) == 2

    # 5. Unified Observable Analytics
    analytics = await get_advanced_analytics(db_session)
    assert analytics["observable_only"] is True
    assert analytics["stars"]["currency"] == "XTR"
    assert analytics["automation"]["workflow_executions"] >= 1
    assert analytics["automation"]["referrals_total"] >= 1
    assert analytics["automation"]["coupon_redemptions"] >= 2

    # 6. Mandatory Test #21: JSON Backup & Restore round-trip (NO secrets leaked + SHA-256 verified)
    db_session.add(UserTag(slug="m7-vip", name="M7 VIP", color="#16a34a"))
    db_session.add(UserSegment(slug="m7-seg", name="M7 Segment", filters={"language": "hi"}))
    await db_session.commit()

    storage = LocalDiskStorageAdapter(str(tmp_path / "backups"))
    backup_svc = BackupService(db_session, storage)
    record = await backup_svc.export_json_backup(actor=owner, notes="Round-trip test")
    await db_session.commit()

    # Assert archive contains NO raw bot token, NO encrypted secrets, NO password hashes
    with storage.open_read(record.storage_key) as f:
        raw_text = f.read().decode("utf-8")
    assert bot_token_raw not in raw_text
    assert "token_encrypted" not in raw_text
    assert "webhook_secret" not in raw_text
    assert "password_hash" not in raw_text
    parsed = json.loads(raw_text)
    assert parsed["secrets_included"] is False
    assert any(b["name"] == "M7 Working Bot" for b in parsed["connected_bots_metadata"])

    # Delete backed-up records to prove restore truly restores them
    await db_session.execute(delete(UserTag).where(UserTag.slug == "m7-vip"))
    await db_session.execute(delete(MessageTemplate).where(MessageTemplate.slug == "exam-help"))
    await db_session.execute(delete(UserSegment).where(UserSegment.slug == "m7-seg"))
    await db_session.execute(delete(Coupon).where(Coupon.code == "EXAM50"))
    await db_session.commit()

    res = await backup_svc.verify_and_restore_backup(record, restore_data=True)
    await db_session.commit()
    assert res["checksum_valid"] is True
    assert res["restored"]["user_tags"] == 1
    assert res["restored"]["message_templates"] == 1
    assert res["restored"]["user_segments"] == 1
    assert res["restored"]["coupons"] == 1

    # Confirm restored records exist again in DB
    assert (await db_session.execute(select(UserTag).where(UserTag.slug == "m7-vip"))).scalar_one_or_none() is not None
    assert (await db_session.execute(select(MessageTemplate).where(MessageTemplate.slug == "exam-help"))).scalar_one_or_none() is not None
    assert (await db_session.execute(select(Coupon).where(Coupon.code == "EXAM50"))).scalar_one_or_none() is not None

    # Confirm tampered backup archive is rejected via SHA-256 mismatch
    archive_path = storage._safe_path(record.storage_key)
    archive_path.write_text(raw_text + "\n// tampered", encoding="utf-8")
    with pytest.raises(ValueError, match="Checksum mismatch"):
        await backup_svc.verify_and_restore_backup(record, restore_data=False)


@pytest.mark.asyncio
async def test_m7_owner_only_guards_on_backups_and_ai(
    app_client: tuple[AsyncClient, FakeTelegramVerifier],
) -> None:
    client, _ = app_client
    # Unauthenticated requests must be rejected
    assert (await client.get("/api/v1/backups")).status_code == 401
    assert (await client.get("/api/v1/ai/status")).status_code == 401
    assert (await client.get("/api/v1/analytics/overview")).status_code == 401
    assert (await client.get("/api/v1/workflows")).status_code == 401
