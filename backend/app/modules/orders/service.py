"""Cart, checkout with atomic stock decrement, and strict order state machine."""

import secrets
from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import new_uuid7
from app.models import Listing, Order, OrderItem, Payment, User
from app.modules.auth.service import write_audit_log
from app.modules.listings.service import decrement_stock_atomic
from app.modules.orders.pincode import get_postal_zone
from app.modules.orders.schemas import (
    CartLineOut,
    CartOut,
    CheckoutItemInput,
    CheckoutRequest,
    OrderItemOut,
    OrderOut,
    PaymentSummaryOut,
)
from app.modules.payments.service import create_razorpay_order_ref, restore_order_stock
from app.modules.realtime.service import publish_realtime_event
from app.modules.search.service import invalidate_search_cache

ALLOWED_ORDER_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"paid", "cancelled"}),
    "paid": frozenset({"confirmed", "refunded"}),
    "confirmed": frozenset({"shipped", "refunded"}),
    "shipped": frozenset({"delivered"}),
    "delivered": frozenset({"refunded"}),
    "cancelled": frozenset(),
    "refunded": frozenset(),
}

CART_TTL_SECONDS = 7 * 86400


def _cart_key(user_id: UUID) -> str:
    return f"kalasaarthi:cart:{user_id}"


async def add_to_cart(
    db: AsyncSession,
    redis: Redis,
    *,
    user_id: UUID,
    listing_id: UUID,
    quantity: int,
) -> CartOut:
    """Add or update item quantity in Redis shopping cart."""
    listing = await db.scalar(
        select(Listing).where(
            Listing.id == listing_id,
            Listing.status == "published",
            Listing.deleted_at.is_(None),
        )
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    if listing.stock_qty < quantity:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Requested quantity exceeds available stock",
        )
    key = _cart_key(user_id)
    await cast("Any", redis.hset(key, str(listing_id), str(quantity)))
    await redis.expire(key, CART_TTL_SECONDS)
    return await get_cart(db, redis, user_id=user_id)


async def remove_from_cart(
    db: AsyncSession,
    redis: Redis,
    *,
    user_id: UUID,
    listing_id: UUID,
) -> CartOut:
    """Remove a listing from the user's Redis cart."""
    await cast("Any", redis.hdel(_cart_key(user_id), str(listing_id)))
    return await get_cart(db, redis, user_id=user_id)


async def get_cart(db: AsyncSession, redis: Redis, *, user_id: UUID) -> CartOut:
    """Resolve current cart line items and live prices from PostgreSQL."""
    raw_map: dict[str, str] = await cast("Any", redis.hgetall(_cart_key(user_id)))
    if not raw_map:
        return CartOut(items=[], total_paise=0)

    listing_ids = [UUID(lid) for lid in raw_map]
    listings = (
        await db.scalars(
            select(Listing).where(
                Listing.id.in_(listing_ids),
                Listing.status == "published",
                Listing.deleted_at.is_(None),
            )
        )
    ).all()
    by_id = {listing.id: listing for listing in listings}

    lines: list[CartLineOut] = []
    total = 0
    for lid_str, qty_str in raw_map.items():
        listing = by_id.get(UUID(lid_str))
        if listing is None:
            continue
        qty = max(1, int(qty_str))
        line_total = listing.price_paise * qty
        total += line_total
        lines.append(
            CartLineOut(
                listing_id=listing.id,
                slug=listing.slug,
                title_en=listing.title_en,
                quantity=qty,
                unit_price_paise=listing.price_paise,
                line_total_paise=line_total,
                available_stock=listing.stock_qty,
            )
        )
    return CartOut(items=lines, total_paise=total)


async def serialize_order(db: AsyncSession, order: Order) -> OrderOut:
    """Load items and payment summary for an order."""
    items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))).all()
    payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
    return OrderOut(
        id=order.id,
        buyer_id=order.buyer_id,
        order_number=order.order_number,
        status=order.status,
        total_paise=order.total_paise,
        currency=order.currency,
        shipping_name=order.shipping_name,
        shipping_phone=order.shipping_phone,
        shipping_address=order.shipping_address,
        shipping_pincode=order.shipping_pincode,
        postal_zone=get_postal_zone(order.shipping_pincode),
        items=[
            OrderItemOut(
                id=i.id,
                listing_id=i.listing_id,
                seller_id=i.seller_id,
                quantity=i.quantity,
                unit_price_paise=i.unit_price_paise,
                line_total_paise=i.line_total_paise,
            )
            for i in items
        ],
        payment=(
            PaymentSummaryOut(
                id=payment.id,
                provider=payment.provider,
                provider_order_id=payment.provider_order_id,
                provider_payment_id=payment.provider_payment_id,
                amount_paise=payment.amount_paise,
                currency=payment.currency,
                status=payment.status,
            )
            if payment
            else None
        ),
        created_at=order.created_at,
    )


async def checkout_order(
    db: AsyncSession,
    redis: Redis,
    settings: Settings,
    *,
    buyer: User,
    payload: CheckoutRequest,
) -> OrderOut:
    """Create an order atomically, decrementing stock in SQL and initializing Razorpay."""
    idem_key = payload.idempotency_key or str(new_uuid7())
    existing = await db.scalar(select(Order).where(Order.idempotency_key == idem_key))
    if existing is not None:
        if existing.buyer_id != buyer.id and buyer.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        return await serialize_order(db, existing)

    requested_items: list[CheckoutItemInput]
    if payload.items:
        requested_items = payload.items
    else:
        cart = await get_cart(db, redis, user_id=buyer.id)
        requested_items = [
            CheckoutItemInput(listing_id=line.listing_id, quantity=line.quantity)
            for line in cart.items
        ]
    if not requested_items:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cart is empty; add items before checkout",
        )

    order_number = f"KS-{datetime.now(UTC).strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    order = Order(
        id=new_uuid7(),
        buyer_id=buyer.id,
        order_number=order_number,
        status="pending",
        total_paise=0,
        currency="INR",
        shipping_name=payload.shipping_name.strip(),
        shipping_phone=payload.shipping_phone.strip(),
        shipping_address=payload.shipping_address.strip(),
        shipping_pincode=payload.shipping_pincode,
        idempotency_key=idem_key,
    )
    db.add(order)
    await db.flush()

    total_paise = 0
    stock_events: list[tuple[UUID, str, int, UUID]] = []

    for req_item in requested_items:
        listing = await db.scalar(
            select(Listing).where(
                Listing.id == req_item.listing_id,
                Listing.status == "published",
                Listing.deleted_at.is_(None),
            )
        )
        if listing is None:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Listing {req_item.listing_id} not available",
            )

        remaining = await decrement_stock_atomic(
            db,
            listing_id=listing.id,
            quantity=req_item.quantity,
        )
        if remaining is None:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Insufficient stock for {listing.title_en or listing.slug}",
            )

        line_total = listing.price_paise * req_item.quantity
        total_paise += line_total
        db.add(
            OrderItem(
                id=new_uuid7(),
                order_id=order.id,
                listing_id=listing.id,
                seller_id=listing.seller_id,
                quantity=req_item.quantity,
                unit_price_paise=listing.price_paise,
                line_total_paise=line_total,
            )
        )
        stock_events.append((listing.id, listing.slug, remaining, listing.seller_id))

    order.total_paise = total_paise
    rp_order_id = create_razorpay_order_ref(
        order_number=order.order_number,
        amount_paise=total_paise,
        settings=settings,
    )
    db.add(
        Payment(
            id=new_uuid7(),
            order_id=order.id,
            provider="razorpay",
            provider_order_id=rp_order_id,
            amount_paise=total_paise,
            currency="INR",
            status="created",
        )
    )
    await write_audit_log(
        db,
        actor_id=buyer.id,
        action="order.created",
        resource_type="order",
        resource_id=str(order.id),
        metadata={"total_paise": total_paise},
    )
    await db.commit()
    await db.refresh(order)

    await redis.delete(_cart_key(buyer.id))
    await invalidate_search_cache(redis)
    seller_ids = list({ev[3] for ev in stock_events})
    for lid, slug, rem, _ in stock_events:
        await publish_realtime_event(
            redis,
            event_type="inventory.updated",
            payload={"listing_id": str(lid), "slug": slug, "stock_qty": rem},
        )
    await publish_realtime_event(
        redis,
        event_type="order.updated",
        payload={
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status,
        },
        target_user_ids=[buyer.id, *seller_ids],
    )
    return await serialize_order(db, order)


async def transition_order_status(
    db: AsyncSession,
    redis: Redis,
    *,
    order: Order,
    actor: User,
    target_status: str,
) -> OrderOut:
    """Enforce order state machine transitions and RBAC."""
    allowed = ALLOWED_ORDER_TRANSITIONS.get(order.status, frozenset())
    if target_status not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid order transition from '{order.status}' to '{target_status}'",
        )

    if target_status == "cancelled":
        if order.buyer_id != actor.id and actor.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        await restore_order_stock(db, redis, order.id)
    elif actor.role not in {"seller", "admin"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    if target_status == "refunded":
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        if payment is not None:
            payment.status = "refunded"
        await restore_order_stock(db, redis, order.id)

    order.status = target_status
    await write_audit_log(
        db,
        actor_id=actor.id,
        action=f"order.status_{target_status}",
        resource_type="order",
        resource_id=str(order.id),
    )
    await db.commit()
    await db.refresh(order)

    await publish_realtime_event(
        redis,
        event_type="order.updated",
        payload={
            "order_id": str(order.id),
            "order_number": order.order_number,
            "status": order.status,
        },
        target_user_ids=[order.buyer_id],
    )
    return await serialize_order(db, order)
