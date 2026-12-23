"""Milestone 5 tests: strict XTR-only invoices, pre_checkout validation (#7/#8), idempotent successful_payment (#6/#9), unique redeem codes, retryable delivery (#10), and confirmed Stars refunds + entitlement revocation (#11)."""

from __future__ import annotations

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.db.session import get_session_factory
from app.models.bots import ConnectedBot
from app.models.shop import AccessEntitlement, Order, PaymentTransaction, Product, ProductCode
from app.repositories.staff_repo import StaffRepository
from app.schemas.bots import BotCreateRequest
from app.services.bot_service import BotService
from app.services.shop_service import ShopService, build_stars_invoice_params
from tests.conftest import FakeTelegramVerifier


class FakeStarsGateway:
    def __init__(self, fail_delivery: bool = False) -> None:
        self.fail_delivery = fail_delivery
        self.delivered: list[tuple[int, str]] = []
        self.invites_created: list[str] = []
        self.invites_revoked: list[str] = []
        self.refunds_called: list[tuple[int, str]] = []

    async def deliver_message(self, bot_id: int, user_id: int, text: str, protect_content: bool = False) -> None:
        if self.fail_delivery:
            raise RuntimeError("Temporary Telegram API outage")
        self.delivered.append((user_id, text))

    async def create_invite_link(self, bot_id: int, channel_chat_id: int, name: str) -> str:
        link = f"https://t.me/+{name}_invite"
        self.invites_created.append(link)
        return link

    async def revoke_invite_link(self, bot_id: int, channel_chat_id: int, invite_link: str) -> None:
        self.invites_revoked.append(invite_link)

    async def refund_star_payment(self, bot_id: int, user_id: int, telegram_payment_charge_id: str) -> bool:
        self.refunds_called.append((user_id, telegram_payment_charge_id))
        return True


@pytest.mark.asyncio
async def test_m5_stars_xtr_payment_idempotency_retry_and_refund(app_client, test_settings, test_cipher) -> None:
    client: AsyncClient = app_client[0]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "owner@test.example.com", "password": "OwnerStrongPass!2026"},
    )
    h = {"X-CSRF-Token": login.json()["csrf_token"]}

    bot = (
        await client.post(
            "/api/v1/bots",
            json={
                "name": "Shop Bot",
                "role": "working",
                "bot_token": "7999111222:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw_shop5",
                "mode": "polling",
            },
            headers=h,
        )
    ).json()
    bot_id = bot["id"]

    # 1. Create redeem-code product + 2 unique codes
    prod = (
        await client.post(
            "/api/v1/shop/products",
            json={
                "sku": "CODE-PACK-1",
                "name": "Test Access Code",
                "product_type": "redeem_code",
                "price_stars": 100,
                "is_subscription_30d": True,
            },
            headers=h,
        )
    ).json()
    assert prod["currency"] == "XTR"
    add_c = await client.post(
        f"/api/v1/shop/products/{prod['id']}/codes",
        json={"codes": ["UNIQUE-AAA", "UNIQUE-BBB"]},
        headers=h,
    )
    assert add_c.json()["added"] == 2

    # 2. Create order and verify strict XTR invoice parameters
    ord_resp = await client.post(
        "/api/v1/shop/orders",
        json={"bot_id": bot_id, "telegram_user_id": 333444555, "product_id": prod["id"]},
        headers=h,
    )
    assert ord_resp.status_code == 201
    order_ref = ord_resp.json()["order_ref"]
    inv = ord_resp.json()["invoice_params"]
    assert inv["currency"] == "XTR"
    assert inv["provider_token"] == ""
    assert len(inv["prices"]) == 1
    assert inv["prices"][0]["amount"] == 100
    assert inv["subscription_period"] == 2592000

    # 3. pre_checkout_query checks (#7, #8) — wrong currency/amount/user rejected; valid does NOT fulfil
    gw = FakeStarsGateway(fail_delivery=True)
    async with get_session_factory()() as session:
        svc = ShopService(session, gateway=gw)
        ok_bad_cur, _ = await svc.validate_pre_checkout_query(
            order_ref=order_ref, telegram_user_id=333444555, currency="USD", total_amount=100
        )
        assert ok_bad_cur is False

        ok_bad_amt, _ = await svc.validate_pre_checkout_query(
            order_ref=order_ref, telegram_user_id=333444555, currency="XTR", total_amount=1
        )
        assert ok_bad_amt is False

        ok_bad_user, _ = await svc.validate_pre_checkout_query(
            order_ref=order_ref, telegram_user_id=999, currency="XTR", total_amount=100
        )
        assert ok_bad_user is False

        ok_good, _ = await svc.validate_pre_checkout_query(
            order_ref=order_ref, telegram_user_id=333444555, currency="XTR", total_amount=100
        )
        assert ok_good is True

        # Still pending (pre_checkout NEVER fulfils!)
        order_row = (await session.execute(select(Order).where(Order.order_ref == order_ref))).scalar_one()
        assert order_row.payment_status == "pending"

        # 4. successful_payment settles order; simulated delivery outage keeps payment_status='paid' (#10)
        tx1, ord1, dup1 = await svc.process_successful_payment(
            bot_id=bot_id,
            order_ref=order_ref,
            telegram_user_id=333444555,
            currency="XTR",
            total_amount=100,
            telegram_payment_charge_id="tg_chg_abc123",
        )
        assert dup1 is False
        assert ord1.payment_status == "paid"
        assert ord1.fulfilment_status == "failed"

        # 5. Duplicate successful_payment update creates NO duplicate tx/code/entitlement (#6, #9)
        tx2, _, dup2 = await svc.process_successful_payment(
            bot_id=bot_id,
            order_ref=order_ref,
            telegram_user_id=333444555,
            currency="XTR",
            total_amount=100,
            telegram_payment_charge_id="tg_chg_abc123",
        )
        assert dup2 is True
        assert tx2.id == tx1.id

        tx_count = int((await session.execute(select(func.count(PaymentTransaction.id)))).scalar_one())
        used_codes = int((await session.execute(select(func.count(ProductCode.id)).where(ProductCode.is_used.is_(True)))).scalar_one())
        assert tx_count == 1
        assert used_codes == 1

        # 6. Retry delivery succeeds WITHOUT charging again and does NOT consume a second code (#10)
        gw.fail_delivery = False
        retried = await svc.deliver_order(ord1)
        assert retried.fulfilment_status == "delivered"
        assert len(gw.delivered) == 1
        used_codes_after = int((await session.execute(select(func.count(ProductCode.id)).where(ProductCode.is_used.is_(True)))).scalar_one())
        assert used_codes_after == 1

        # 7. Refund requires confirmation via API, records refund, calls gateway & revokes entitlement (#11)
        tx_id = tx1.id

    bad_ref = await client.post(
        f"/api/v1/shop/transactions/{tx_id}/refund",
        json={"reason": "No confirm", "confirmed": False},
        headers=h,
    )
    assert bad_ref.status_code == 400

    # Attach fake gateway on app.state for API refund call
    client._transport.app.state.stars_gateway = gw  # type: ignore[attr-defined]
    good_ref = await client.post(
        f"/api/v1/shop/transactions/{tx_id}/refund",
        json={"reason": "Student requested refund", "confirmed": True},
        headers=h,
    )
    assert good_ref.status_code == 200
    assert gw.refunds_called == [(333444555, "tg_chg_abc123")]

    async with get_session_factory()() as session:
        ent = (await session.execute(select(AccessEntitlement))).scalars().first()
        assert ent is not None
        assert ent.status == "revoked"

    # Shop summary reflects net 0 Stars after full refund
    summary = (await client.get("/api/v1/shop/summary")).json()
    assert summary["gross_stars"] == 100
    assert summary["refunded_stars"] == 100
    assert summary["net_stars"] == 0

    # Sanity helper checks
    _ = (test_settings, test_cipher, StaffRepository, BotCreateRequest, BotService, FakeTelegramVerifier, ConnectedBot, Product, build_stars_invoice_params)
