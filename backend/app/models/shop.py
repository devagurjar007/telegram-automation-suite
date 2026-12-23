"""Milestone 5 ORM models: Digital Shop, Redeem Codes, Orders, Telegram Stars (XTR) Ledger, Refunds, and Access Entitlements."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONDict, SoftDeleteMixin, TimestampMixin, utcnow


class ProductCategory(Base, TimestampMixin):
    __tablename__ = "product_categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class Product(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("product_categories.id", ondelete="SET NULL"), nullable=True
    )
    sku: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(180), nullable=False)
    short_description: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    full_description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    product_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="single_file"
    )  # single_file|file_bundle|redeem_code|course_access|test_series_access|channel_access|manual|free_registration
    price_stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="XTR")
    is_subscription_30d: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    access_duration_days: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = permanent
    stock_quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)  # None = unlimited
    linked_course_id: Mapped[int | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL"), nullable=True
    )
    linked_channel_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    protect_content: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active", index=True)
    terms_note: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Digital items are paid via Telegram Stars (XTR). Telegram cannot prevent screenshots or external copying.",
    )

    files: Mapped[list[ProductFile]] = relationship(
        back_populates="product", cascade="all, delete-orphan", lazy="selectin"
    )


class ProductFile(Base):
    __tablename__ = "product_files"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    file_asset_id: Mapped[str | None] = mapped_column(
        ForeignKey("file_assets.id", ondelete="SET NULL"), nullable=True
    )
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    product: Mapped[Product] = relationship(back_populates="files")


class ProductCode(Base):
    """One-time unique redeem codes pool — each code can be issued strictly once."""

    __tablename__ = "product_codes"
    __table_args__ = (UniqueConstraint("product_id", "code_value", name="uq_product_code_value"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True
    )
    code_value: Mapped[str] = mapped_column(String(128), nullable=False)
    is_used: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    issued_to_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    issued_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Order(Base, TimestampMixin):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_ref: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="XTR")
    total_stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    payment_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", index=True
    )  # pending | paid | refunded | cancelled | failed
    fulfilment_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", index=True
    )  # pending | delivered | manual_pending | failed | revoked
    delivery_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_payload: Mapped[dict[str, Any]] = mapped_column(JSONDict, nullable=False, default=dict)
    manual_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    items: Mapped[list[OrderItem]] = relationship(
        back_populates="order", cascade="all, delete-orphan", lazy="selectin"
    )


class OrderItem(Base):
    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=False
    )
    product_name: Mapped[str] = mapped_column(String(180), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_stars: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    order: Mapped[Order] = relationship(back_populates="items")


class PaymentTransaction(Base):
    """Append-only Telegram Stars (XTR) ledger with unique charge ID for strict idempotency."""

    __tablename__ = "payment_transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bot_id: Mapped[int] = mapped_column(
        ForeignKey("connected_bots.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="XTR")
    amount_stars: Mapped[int] = mapped_column(Integer, nullable=False)
    telegram_payment_charge_id: Mapped[str] = mapped_column(
        String(160), unique=True, nullable=False, index=True
    )
    provider_payment_charge_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    invoice_payload: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="succeeded"
    )  # succeeded | refunded
    is_subscription_payment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class PaymentRefund(Base):
    __tablename__ = "payment_refunds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    transaction_id: Mapped[int] = mapped_column(
        ForeignKey("payment_transactions.id", ondelete="RESTRICT"), unique=True, nullable=False
    )
    order_id: Mapped[int] = mapped_column(
        ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    amount_stars: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    refunded_by_staff_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="refunded")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AccessEntitlement(Base, TimestampMixin):
    __tablename__ = "access_entitlements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int | None] = mapped_column(
        ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True
    )
    product_id: Mapped[int | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL"), nullable=True
    )
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    entitlement_type: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # file | redeem_code | course | test_series | channel
    target_ref: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    invite_link: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="active", index=True
    )  # active | expired | revoked
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
