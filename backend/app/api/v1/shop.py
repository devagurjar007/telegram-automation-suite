"""Milestone 5 REST API routes: Products, Redeem Codes, Orders, Retry Delivery, Stars (XTR) Ledger, Refunds, and Entitlements."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission
from app.core.rbac import Permission
from app.db.session import get_db
from app.models.shop import (
    AccessEntitlement,
    Order,
    PaymentRefund,
    PaymentTransaction,
    Product,
    ProductCategory,
    ProductCode,
    ProductFile,
)
from app.services.core_bot_service import slugify
from app.services.shop_service import STARS_CURRENCY, ShopService, build_stars_invoice_params

router = APIRouter(tags=["shop-stars"])


class CategoryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=2, max_length=64)
    name: str = Field(..., min_length=2, max_length=180)
    short_description: str = ""
    product_type: str = "single_file"
    price_stars: int = Field(..., ge=0, le=100000)
    is_subscription_30d: bool = False
    access_duration_days: int | None = Field(default=None, ge=1)
    stock_quantity: int | None = Field(default=None, ge=0)
    linked_course_id: int | None = None
    linked_channel_chat_id: int | None = None
    protect_content: bool = False
    featured: bool = False
    file_urls: list[str] = Field(default_factory=list)


class AddCodesRequest(BaseModel):
    codes: list[str] = Field(..., min_length=1)


class OrderCreateRequest(BaseModel):
    bot_id: int
    telegram_user_id: int = Field(..., gt=0)
    product_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class RefundRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    confirmed: bool = False


class ManualFulfilRequest(BaseModel):
    notes: str = Field(default="", max_length=2000)


@router.get("/shop/summary")
async def shop_summary(
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    total_products = int((await db.execute(select(func.count(Product.id)).where(Product.deleted_at.is_(None)))).scalar_one())
    total_orders = int((await db.execute(select(func.count(Order.id)))).scalar_one())
    paid_orders = int((await db.execute(select(func.count(Order.id)).where(Order.payment_status == "paid"))).scalar_one())
    failed_deliveries = int((await db.execute(select(func.count(Order.id)).where(Order.fulfilment_status == "failed"))).scalar_one())
    gross_stars = int((await db.execute(select(func.coalesce(func.sum(PaymentTransaction.amount_stars), 0)))).scalar_one())
    refunded_stars = int((await db.execute(select(func.coalesce(func.sum(PaymentRefund.amount_stars), 0)))).scalar_one())
    return {
        "currency": STARS_CURRENCY,
        "total_products": total_products,
        "total_orders": total_orders,
        "paid_orders": paid_orders,
        "failed_deliveries": failed_deliveries,
        "gross_stars": gross_stars,
        "refunded_stars": refunded_stars,
        "net_stars": gross_stars - refunded_stars,
    }


@router.get("/shop/categories")
async def list_categories(
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(ProductCategory).order_by(ProductCategory.name.asc()))).scalars().all()
    return [{"id": c.id, "slug": c.slug, "name": c.name} for c in rows]


@router.post("/shop/categories", status_code=201)
async def create_category(
    payload: CategoryCreate,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    c = ProductCategory(slug=slugify(payload.name), name=payload.name.strip(), description=payload.description)
    db.add(c)
    await db.commit()
    return {"id": c.id, "slug": c.slug, "name": c.name}


@router.get("/shop/products")
async def list_products(
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(select(Product).where(Product.deleted_at.is_(None)).order_by(Product.id.desc()))
    ).scalars().all()
    out: list[dict[str, Any]] = []
    for p in rows:
        unused_codes = 0
        if p.product_type == "redeem_code":
            unused_codes = int(
                (
                    await db.execute(
                        select(func.count(ProductCode.id)).where(
                            ProductCode.product_id == p.id, ProductCode.is_used.is_(False)
                        )
                    )
                ).scalar_one()
            )
        out.append({
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "short_description": p.short_description,
            "product_type": p.product_type,
            "price_stars": p.price_stars,
            "currency": p.currency,
            "is_subscription_30d": p.is_subscription_30d,
            "stock_quantity": p.stock_quantity,
            "unused_codes": unused_codes,
            "protect_content": p.protect_content,
            "status": p.status,
        })
    return out


@router.post("/shop/products", status_code=201)
async def create_product(
    payload: ProductCreate,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    exists = (await db.execute(select(Product).where(Product.sku == payload.sku.strip()))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail=f"SKU '{payload.sku}' already exists")
    p = Product(
        sku=payload.sku.strip(),
        name=payload.name.strip(),
        short_description=payload.short_description,
        product_type=payload.product_type,
        price_stars=payload.price_stars,
        currency=STARS_CURRENCY,
        is_subscription_30d=payload.is_subscription_30d,
        access_duration_days=payload.access_duration_days,
        stock_quantity=payload.stock_quantity,
        linked_course_id=payload.linked_course_id,
        linked_channel_chat_id=payload.linked_channel_chat_id,
        protect_content=payload.protect_content,
        featured=payload.featured,
    )
    db.add(p)
    await db.flush()
    for idx, url in enumerate(payload.file_urls):
        if url.strip():
            db.add(ProductFile(product_id=p.id, title=f"File {idx + 1}", url=url.strip(), order_index=idx))
    await db.commit()
    return {"id": p.id, "sku": p.sku, "currency": p.currency}


@router.post("/shop/products/{product_id}/codes", status_code=201)
async def add_redeem_codes(
    product_id: int,
    payload: AddCodesRequest,
    ctx: AuthContext = Depends(require_permission(Permission.SHOP_MANAGE.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    added = 0
    for raw in payload.codes:
        val = raw.strip()
        if not val:
            continue
        exists = (
            await db.execute(
                select(ProductCode).where(ProductCode.product_id == product_id, ProductCode.code_value == val)
            )
        ).scalar_one_or_none()
        if not exists:
            db.add(ProductCode(product_id=product_id, code_value=val))
            added += 1
    await db.commit()
    return {"added": added}


@router.post("/shop/orders", status_code=201)
async def create_order_endpoint(
    payload: OrderCreateRequest,
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    product = await db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    order = await ShopService(db).create_order(
        bot_id=payload.bot_id,
        telegram_user_id=payload.telegram_user_id,
        product=product,
        quantity=payload.quantity,
    )
    invoice_params = build_stars_invoice_params(order, product)
    return {
        "id": order.id,
        "order_ref": order.order_ref,
        "currency": order.currency,
        "total_stars": order.total_stars,
        "payment_status": order.payment_status,
        "invoice_params": invoice_params,
    }


@router.get("/shop/orders")
async def list_orders(
    payment_status: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(Order).order_by(Order.id.desc()).limit(100)
    if payment_status:
        stmt = stmt.where(Order.payment_status == payment_status)
    rows = (await db.execute(stmt)).scalars().all()
    return [
        {
            "id": o.id,
            "order_ref": o.order_ref,
            "telegram_user_id": o.telegram_user_id,
            "currency": o.currency,
            "total_stars": o.total_stars,
            "payment_status": o.payment_status,
            "fulfilment_status": o.fulfilment_status,
            "delivery_attempts": o.delivery_attempts,
            "delivery_error": o.delivery_error,
            "manual_notes": o.manual_notes,
            "created_at": o.created_at,
        }
        for o in rows
    ]


@router.post("/shop/orders/{order_id}/retry-delivery")
async def retry_delivery(
    order_id: int,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_FULFIL.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    order = await db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    gateway = getattr(request.app.state, "stars_gateway", None)
    updated = await ShopService(db, gateway=gateway).deliver_order(order)
    return {
        "order_ref": updated.order_ref,
        "payment_status": updated.payment_status,
        "fulfilment_status": updated.fulfilment_status,
        "delivery_attempts": updated.delivery_attempts,
        "delivery_error": updated.delivery_error,
    }


@router.post("/shop/orders/{order_id}/manual-fulfil")
async def manual_fulfil(
    order_id: int,
    payload: ManualFulfilRequest,
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_FULFIL.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    order = await db.get(Order, order_id)
    if order is None or order.payment_status != "paid":
        raise HTTPException(status_code=400, detail="Only paid orders can be marked manually fulfilled.")
    order.fulfilment_status = "delivered"
    order.manual_notes = payload.notes
    await db.commit()
    return {"order_ref": order.order_ref, "fulfilment_status": order.fulfilment_status}


@router.get("/shop/transactions")
async def list_transactions(
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(PaymentTransaction).order_by(PaymentTransaction.id.desc()).limit(100))).scalars().all()
    return [
        {
            "id": t.id,
            "order_id": t.order_id,
            "telegram_user_id": t.telegram_user_id,
            "currency": t.currency,
            "amount_stars": t.amount_stars,
            "telegram_payment_charge_id": t.telegram_payment_charge_id,
            "status": t.status,
            "is_subscription_payment": t.is_subscription_payment,
            "created_at": t.created_at,
        }
        for t in rows
    ]


@router.post("/shop/transactions/{tx_id}/refund")
async def refund_transaction(
    tx_id: int,
    payload: RefundRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission(Permission.PAYMENTS_REFUND.value)),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not payload.confirmed:
        raise HTTPException(status_code=400, detail="Explicit refund confirmation is required.")
    gateway = getattr(request.app.state, "stars_gateway", None)
    refund = await ShopService(db, gateway=gateway).issue_refund(
        transaction_id=tx_id, reason=payload.reason, actor=ctx.user
    )
    return {
        "refund_id": refund.id,
        "transaction_id": refund.transaction_id,
        "amount_stars": refund.amount_stars,
        "status": refund.status,
    }


@router.get("/shop/entitlements")
async def list_entitlements(
    ctx: AuthContext = Depends(require_permission(Permission.ORDERS_VIEW.value)),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    rows = (await db.execute(select(AccessEntitlement).order_by(AccessEntitlement.id.desc()).limit(100))).scalars().all()
    return [
        {
            "id": e.id,
            "telegram_user_id": e.telegram_user_id,
            "entitlement_type": e.entitlement_type,
            "target_ref": e.target_ref,
            "status": e.status,
            "expires_at": e.expires_at,
        }
        for e in rows
    ]
