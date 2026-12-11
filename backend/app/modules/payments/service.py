"""Payment gateway integration (Razorpay test/live) and idempotent webhook processing."""

import hashlib
import hmac
import secrets
from typing import Any

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import Listing, Order, OrderItem, Payment
from app.modules.auth.service import write_audit_log
from app.modules.realtime.service import publish_realtime_event
from app.modules.search.service import invalidate_search_cache


def create_razorpay_order_ref(
    *,
    order_number: str,
    amount_paise: int,
    settings: Settings,
) -> str:
    """Create a Razorpay order reference (deterministic test-mode ID when unconfigured)."""
    if settings.razorpay_mode == "test" and not settings.razorpay_key_id:
        return f"order_test_{order_number.lower()}_{secrets.token_hex(4)}"
    if not (settings.razorpay_key_id and settings.razorpay_key_secret):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Payment gateway credentials not configured",
        )
    import httpx

    resp = httpx.post(
        "https://api.razorpay.com/v1/orders",
        auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
        json={
            "amount": amount_paise,
            "currency": "INR",
            "receipt": order_number,
        },
        timeout=10.0,
    )
    resp.raise_for_status()
    return str(resp.json()["id"])


def verify_hmac_signature(payload_bytes: bytes, signature: str, secret: str) -> bool:
    """Constant-time HMAC-SHA256 verification."""
    if not secret or not signature:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


async def restore_order_stock(db: AsyncSession, redis: Redis, order_id: Any) -> None:
    """Restore inventory when a pending/failed order is cancelled or refunded."""
    items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == order_id))).all()
    for item in items:
        new_qty = await db.scalar(
            update(Listing)
            .where(Listing.id == item.listing_id, Listing.deleted_at.is_(None))
            .values(stock_qty=Listing.stock_qty + item.quantity, version=Listing.version + 1)
            .returning(Listing.stock_qty)
        )
        if new_qty is not None:
            listing = await db.scalar(select(Listing).where(Listing.id == item.listing_id))
            if listing is not None:
                await publish_realtime_event(
                    redis,
                    event_type="inventory.updated",
                    payload={
                        "listing_id": str(listing.id),
                        "slug": listing.slug,
                        "stock_qty": new_qty,
                    },
                )
    await invalidate_search_cache(redis)


async def process_razorpay_webhook(
    db: AsyncSession,
    redis: Redis,
    settings: Settings,
    *,
    raw_body: bytes,
    signature: str | None,
    event_id: str | None,
    payload: dict[str, Any],
) -> str:
    """Verify Razorpay webhook signature and apply payment state transition idempotently."""
    secret = settings.razorpay_webhook_secret
    if not verify_hmac_signature(raw_body, signature or "", secret):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Razorpay webhook signature",
        )

    resolved_event_id = (event_id or "").strip()
    if resolved_event_id:
        already = await db.scalar(
            select(Payment).where(Payment.webhook_event_id == resolved_event_id)
        )
        if already is not None:
            return "duplicate_ignored"

    event_name = str(payload.get("event", ""))
    payment_entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
    provider_order_id = str(payment_entity.get("order_id", ""))
    provider_payment_id = str(payment_entity.get("id", "")) or None

    payment = await db.scalar(select(Payment).where(Payment.provider_order_id == provider_order_id))
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Matching payment order not found",
        )

    order = await db.scalar(select(Order).where(Order.id == payment.order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    if resolved_event_id:
        payment.webhook_event_id = resolved_event_id
    if provider_payment_id:
        payment.provider_payment_id = provider_payment_id
    payment.raw_payload = payload

    if event_name == "payment.captured":
        if payment.status == "captured":
            await db.commit()
            return "duplicate_ignored"
        payment.status = "captured"
        if order.status == "pending":
            order.status = "paid"
        await write_audit_log(
            db,
            actor_id=order.buyer_id,
            action="payment.captured",
            resource_type="order",
            resource_id=str(order.id),
            metadata={"provider_payment_id": provider_payment_id},
        )
        await db.commit()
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
        return "captured"

    if event_name == "payment.failed":
        if payment.status == "failed":
            await db.commit()
            return "duplicate_ignored"
        payment.status = "failed"
        if order.status == "pending":
            order.status = "cancelled"
            await restore_order_stock(db, redis, order.id)
        await write_audit_log(
            db,
            actor_id=order.buyer_id,
            action="payment.failed",
            resource_type="order",
            resource_id=str(order.id),
        )
        await db.commit()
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
        return "failed"

    await db.commit()
    return "ignored"
