"""Milestone 5 Digital Shop & Telegram Stars (XTR) service.

Strictly enforces XTR-only pricing, empty provider_token, fast pre_checkout_query checks,
idempotent successful_payment settlement, single-use redeem codes, retryable delivery,
and official refundStarPayment flow.
"""

from __future__ import annotations

import logging
import uuid
from datetime import timedelta
from typing import Any, Protocol

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models.education import Enrolment
from app.models.shop import (
    AccessEntitlement,
    Order,
    OrderItem,
    PaymentRefund,
    PaymentTransaction,
    Product,
    ProductCode,
)
from app.models.system import StaffUser
from app.services.audit_service import AuditService

logger = logging.getLogger(__name__)
STARS_CURRENCY = "XTR"
STARS_SUBSCRIPTION_PERIOD_SECONDS = 2592000  # Official 30-day Telegram Stars subscription period
MAX_STARS_SUBSCRIPTION_PRICE = 10000


class StarsDeliveryGateway(Protocol):
    async def deliver_message(self, bot_id: int, user_id: int, text: str, protect_content: bool = False) -> None: ...
    async def create_invite_link(self, bot_id: int, channel_chat_id: int, name: str) -> str: ...
    async def revoke_invite_link(self, bot_id: int, channel_chat_id: int, invite_link: str) -> None: ...
    async def refund_star_payment(self, bot_id: int, user_id: int, telegram_payment_charge_id: str) -> bool: ...


def build_stars_invoice_params(order: Order, product: Product) -> dict[str, Any]:
    """Build official Bot API sendInvoice / createInvoiceLink payload strictly for XTR."""
    if order.currency != STARS_CURRENCY or product.currency != STARS_CURRENCY:
        raise ValueError("Only Telegram Stars (XTR) currency is allowed for digital goods.")
    if product.is_subscription_30d and order.total_stars > MAX_STARS_SUBSCRIPTION_PRICE:
        raise ValueError(f"Stars subscription price cannot exceed {MAX_STARS_SUBSCRIPTION_PRICE} XTR.")
    params: dict[str, Any] = {
        "title": product.name[:32],
        "description": (product.short_description or product.name)[:255],
        "payload": order.order_ref,
        "provider_token": "",  # Must be empty/omitted for Telegram Stars (XTR)
        "currency": STARS_CURRENCY,
        "prices": [{"label": product.name[:32], "amount": int(order.total_stars)}],
    }
    if product.is_subscription_30d:
        params["subscription_period"] = STARS_SUBSCRIPTION_PERIOD_SECONDS
    return params


class ShopService:
    def __init__(self, session: AsyncSession, gateway: StarsDeliveryGateway | None = None) -> None:
        self.session = session
        self.gateway = gateway
        self.audit = AuditService(session)

    async def create_order(self, *, bot_id: int, telegram_user_id: int, product: Product, quantity: int = 1) -> Order:
        if product.status != "active" or product.deleted_at is not None:
            raise HTTPException(status_code=400, detail="Product is not available for purchase.")
        if product.currency != STARS_CURRENCY:
            raise HTTPException(status_code=400, detail="Only Telegram Stars (XTR) is supported.")
        if quantity != 1 and product.product_type in ("course_access", "channel_access", "test_series_access", "redeem_code"):
            raise HTTPException(status_code=400, detail="Quantity must be 1 for access or redeem-code products.")
        if product.stock_quantity is not None and product.stock_quantity < quantity:
            raise HTTPException(status_code=409, detail="Insufficient stock.")
        if product.product_type == "redeem_code":
            avail_codes = int(
                (
                    await self.session.execute(
                        select(func.count(ProductCode.id)).where(
                            ProductCode.product_id == product.id, ProductCode.is_used.is_(False)
                        )
                    )
                ).scalar_one()
            )
            if avail_codes < 1:
                raise HTTPException(status_code=409, detail="Out of redeem codes for this product.")

        order = Order(
            order_ref=f"ORD-{uuid.uuid4().hex[:12].upper()}",
            bot_id=bot_id,
            telegram_user_id=telegram_user_id,
            currency=STARS_CURRENCY,
            total_stars=int(product.price_stars) * int(quantity),
            payment_status="pending",
            fulfilment_status="pending",
        )
        self.session.add(order)
        await self.session.flush()
        self.session.add(
            OrderItem(
                order_id=order.id,
                product_id=product.id,
                product_name=product.name,
                quantity=quantity,
                unit_stars=int(product.price_stars),
            )
        )
        await self.session.commit()
        await self.session.refresh(order)
        return order

    async def validate_pre_checkout_query(
        self,
        *,
        order_ref: str,
        telegram_user_id: int,
        currency: str,
        total_amount: int,
    ) -> tuple[bool, str]:
        """Fast validation before Telegram charges Stars. NEVER fulfils the order."""
        if currency != STARS_CURRENCY:
            return False, "Only Telegram Stars (XTR) payments are accepted."
        order = (
            await self.session.execute(select(Order).where(Order.order_ref == order_ref))
        ).scalar_one_or_none()
        if order is None:
            return False, "Order not found or expired."
        if int(order.telegram_user_id) != int(telegram_user_id):
            return False, "Order does not belong to this Telegram account."
        if order.payment_status != "pending":
            return False, "Order is already processed or cancelled."
        if int(total_amount) != int(order.total_stars):
            return False, "Payment amount does not match expected Stars price."

        for item in order.items:
            product = await self.session.get(Product, item.product_id)
            if product is None or product.status != "active" or product.deleted_at is not None:
                return False, "Product is no longer available."
            if product.stock_quantity is not None and product.stock_quantity < item.quantity:
                return False, "Product is out of stock."
            if product.product_type == "redeem_code":
                avail = int(
                    (
                        await self.session.execute(
                            select(func.count(ProductCode.id)).where(
                                ProductCode.product_id == product.id, ProductCode.is_used.is_(False)
                            )
                        )
                    ).scalar_one()
                )
                if avail < 1:
                    return False, "No redeem codes currently available."
        return True, ""

    async def process_successful_payment(
        self,
        *,
        bot_id: int,
        order_ref: str,
        telegram_user_id: int,
        currency: str,
        total_amount: int,
        telegram_payment_charge_id: str,
        provider_payment_charge_id: str | None = None,
        is_subscription_payment: bool = False,
    ) -> tuple[PaymentTransaction, Order, bool]:
        """Idempotently settle a verified successful_payment update.

        Returns (transaction, order, is_duplicate).
        """
        if currency != STARS_CURRENCY:
            raise HTTPException(status_code=400, detail="Invalid payment currency; expected XTR.")
        if not telegram_payment_charge_id:
            raise HTTPException(status_code=400, detail="Missing telegram_payment_charge_id.")

        # Idempotency check 1: existing charge ID
        existing_tx = (
            await self.session.execute(
                select(PaymentTransaction).where(
                    PaymentTransaction.telegram_payment_charge_id == telegram_payment_charge_id
                )
            )
        ).scalar_one_or_none()
        if existing_tx is not None:
            order = await self.session.get(Order, existing_tx.order_id)
            assert order is not None
            return existing_tx, order, True

        order = (
            await self.session.execute(select(Order).where(Order.order_ref == order_ref))
        ).scalar_one_or_none()
        if order is None:
            raise HTTPException(status_code=404, detail="Matching order not found for payment.")
        if int(order.telegram_user_id) != int(telegram_user_id):
            raise HTTPException(status_code=400, detail="Payer Telegram ID does not match order.")
        if int(total_amount) != int(order.total_stars):
            raise HTTPException(
                status_code=400,
                detail=f"Paid amount ({total_amount} XTR) does not match expected order total ({order.total_stars} XTR).",
            )

        tx = PaymentTransaction(
            order_id=order.id,
            bot_id=bot_id,
            telegram_user_id=telegram_user_id,
            currency=STARS_CURRENCY,
            amount_stars=int(total_amount),
            telegram_payment_charge_id=telegram_payment_charge_id,
            provider_payment_charge_id=provider_payment_charge_id,
            invoice_payload=order_ref,
            status="succeeded",
            is_subscription_payment=is_subscription_payment,
            created_at=utcnow(),
        )
        self.session.add(tx)
        order.payment_status = "paid"

        try:
            await self.session.flush()
        except IntegrityError:
            await self.session.rollback()
            existing_tx = (
                await self.session.execute(
                    select(PaymentTransaction).where(
                        PaymentTransaction.telegram_payment_charge_id == telegram_payment_charge_id
                    )
                )
            ).scalar_one()
            existing_order = await self.session.get(Order, existing_tx.order_id)
            assert existing_order is not None
            return existing_tx, existing_order, True

        # Decrement stock where tracked
        for item in order.items:
            product = await self.session.get(Product, item.product_id)
            if product and product.stock_quantity is not None:
                product.stock_quantity = max(0, product.stock_quantity - item.quantity)

        await self.audit.log(
            action="payment.stars_succeeded",
            target_type="order",
            target_id=order.order_ref,
            actor_telegram_id=telegram_user_id,
            actor_label=f"tg:{telegram_user_id}",
            details={"amount_stars": total_amount, "currency": STARS_CURRENCY},
        )
        await self.session.commit()

        # Trigger fulfilment (safe to fail & retry WITHOUT charging again!)
        await self.deliver_order(order)
        return tx, order, False

    async def deliver_order(self, order: Order) -> Order:
        """Fulfil a PAID order safely; failures preserve payment_status='paid' for retry."""
        if order.payment_status != "paid":
            raise HTTPException(status_code=400, detail="Cannot fulfil an unpaid order.")
        if order.fulfilment_status == "delivered":
            return order

        order.delivery_attempts += 1
        delivered_artifacts: dict[str, Any] = dict(order.delivery_payload or {})
        now = utcnow()
        try:
            for item in order.items:
                product = await self.session.get(Product, item.product_id)
                if product is None:
                    raise RuntimeError("Referenced product missing.")

                expires_at = (
                    now + timedelta(days=product.access_duration_days)
                    if product.access_duration_days
                    else (now + timedelta(days=30) if product.is_subscription_30d else None)
                )

                if product.product_type == "manual":
                    order.fulfilment_status = "manual_pending"
                    await self.session.commit()
                    return order

                if product.product_type == "redeem_code":
                    # Avoid double-issuing on retry if already attached
                    if f"code_{product.id}" not in delivered_artifacts:
                        code = (
                            await self.session.execute(
                                select(ProductCode)
                                .where(
                                    ProductCode.product_id == product.id,
                                    ProductCode.is_used.is_(False),
                                )
                                .order_by(ProductCode.id.asc())
                                .with_for_update()
                            )
                        ).scalars().first()
                        if code is None:
                            raise RuntimeError("No unused redeem codes left in pool.")
                        code.is_used = True
                        code.issued_to_user_id = order.telegram_user_id
                        code.issued_order_id = order.id
                        code.issued_at = now
                        delivered_artifacts[f"code_{product.id}"] = code.code_value
                        self.session.add(
                            AccessEntitlement(
                                order_id=order.id,
                                product_id=product.id,
                                telegram_user_id=order.telegram_user_id,
                                entitlement_type="redeem_code",
                                target_ref=code.code_value,
                                expires_at=expires_at,
                            )
                        )
                    if self.gateway:
                        await self.gateway.deliver_message(
                            order.bot_id,
                            order.telegram_user_id,
                            f"Order {order.order_ref} fulfilled!\nYour code: <code>{delivered_artifacts[f'code_{product.id}']}</code>",
                            protect_content=product.protect_content,
                        )

                elif product.product_type in ("single_file", "file_bundle"):
                    file_refs = [f.url or f.file_asset_id or f.title for f in product.files]
                    delivered_artifacts[f"files_{product.id}"] = file_refs
                    self.session.add(
                        AccessEntitlement(
                            order_id=order.id,
                            product_id=product.id,
                            telegram_user_id=order.telegram_user_id,
                            entitlement_type="file",
                            target_ref=product.sku,
                            expires_at=expires_at,
                        )
                    )
                    if self.gateway:
                        summary = "\n".join(f"• {ref}" for ref in file_refs) or product.name
                        await self.gateway.deliver_message(
                            order.bot_id,
                            order.telegram_user_id,
                            f"Order {order.order_ref} — {product.name}:\n{summary}",
                            protect_content=product.protect_content,
                        )

                elif product.product_type == "course_access" and product.linked_course_id:
                    exists_enrol = (
                        await self.session.execute(
                            select(Enrolment).where(
                                Enrolment.course_id == product.linked_course_id,
                                Enrolment.telegram_user_id == order.telegram_user_id,
                            )
                        )
                    ).scalar_one_or_none()
                    if not exists_enrol:
                        self.session.add(
                            Enrolment(
                                course_id=product.linked_course_id,
                                telegram_user_id=order.telegram_user_id,
                                source="purchase",
                                status="active",
                                expires_at=expires_at,
                            )
                        )
                    self.session.add(
                        AccessEntitlement(
                            order_id=order.id,
                            product_id=product.id,
                            telegram_user_id=order.telegram_user_id,
                            entitlement_type="course",
                            target_ref=str(product.linked_course_id),
                            expires_at=expires_at,
                        )
                    )
                    if self.gateway:
                        await self.gateway.deliver_message(
                            order.bot_id,
                            order.telegram_user_id,
                            f"Course access granted for {product.name}! Use /mycourses to view.",
                        )

                elif product.product_type == "channel_access" and product.linked_channel_chat_id:
                    link = delivered_artifacts.get(f"invite_{product.id}")
                    if not link and self.gateway:
                        link = await self.gateway.create_invite_link(
                            order.bot_id,
                            int(product.linked_channel_chat_id),
                            f"{order.order_ref}",
                        )
                        delivered_artifacts[f"invite_{product.id}"] = link
                    self.session.add(
                        AccessEntitlement(
                            order_id=order.id,
                            product_id=product.id,
                            telegram_user_id=order.telegram_user_id,
                            entitlement_type="channel",
                            target_ref=str(product.linked_channel_chat_id),
                            invite_link=link,
                            expires_at=expires_at,
                        )
                    )
                    if self.gateway and link:
                        await self.gateway.deliver_message(
                            order.bot_id,
                            order.telegram_user_id,
                            f"Private access invite for {product.name}: {link}",
                        )

            order.delivery_payload = delivered_artifacts
            order.fulfilment_status = "delivered"
            order.delivery_error = None
            await self.session.commit()
        except Exception as exc:
            order.delivery_payload = delivered_artifacts
            order.fulfilment_status = "failed"
            order.delivery_error = str(exc)[:1000]
            await self.session.commit()
            logger.warning("Order %s delivery failed (retryable): %s", order.order_ref, exc)
        return order

    async def issue_refund(
        self,
        *,
        transaction_id: int,
        reason: str,
        actor: StaffUser,
    ) -> PaymentRefund:
        tx = await self.session.get(PaymentTransaction, transaction_id)
        if tx is None:
            raise HTTPException(status_code=404, detail="Transaction not found.")
        if tx.status == "refunded":
            raise HTTPException(status_code=409, detail="Transaction is already refunded.")

        if self.gateway is not None:
            ok = await self.gateway.refund_star_payment(
                tx.bot_id, int(tx.telegram_user_id), tx.telegram_payment_charge_id
            )
            if not ok:
                raise HTTPException(status_code=502, detail="Telegram Stars refund request failed.")

        order = await self.session.get(Order, tx.order_id)
        assert order is not None
        tx.status = "refunded"
        order.payment_status = "refunded"
        order.fulfilment_status = "revoked"

        refund = PaymentRefund(
            transaction_id=tx.id,
            order_id=order.id,
            telegram_user_id=tx.telegram_user_id,
            amount_stars=tx.amount_stars,
            reason=reason.strip(),
            refunded_by_staff_id=actor.id,
            status="refunded",
            created_at=utcnow(),
        )
        self.session.add(refund)

        # Revoke active entitlements tied to this order
        ents = (
            await self.session.execute(
                select(AccessEntitlement).where(
                    AccessEntitlement.order_id == order.id,
                    AccessEntitlement.status == "active",
                )
            )
        ).scalars().all()
        for ent in ents:
            ent.status = "revoked"
            if ent.entitlement_type == "channel" and ent.invite_link and self.gateway:
                try:
                    await self.gateway.revoke_invite_link(
                        order.bot_id, int(ent.target_ref), ent.invite_link
                    )
                except Exception:
                    pass

        await self.audit.log(
            action="payment.stars_refunded",
            target_type="payment_transaction",
            target_id=str(tx.id),
            actor=actor,
            details={"amount_stars": tx.amount_stars, "reason": reason},
        )
        await self.session.commit()
        await self.session.refresh(refund)
        return refund
