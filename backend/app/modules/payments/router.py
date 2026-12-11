"""Payment verification and Razorpay idempotent webhook endpoints."""

import json
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select

from app.models import Order, Payment
from app.modules.auth.dependencies import AppSettings, CurrentUser, DbSession, RedisClient
from app.modules.auth.service import write_audit_log
from app.modules.payments.service import process_razorpay_webhook, verify_hmac_signature
from app.modules.realtime.service import publish_realtime_event

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])


class VerifyPaymentRequest(BaseModel):
    """Client checkout callback signature verification payload."""

    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@router.post("/verify")
async def verify_client_payment(
    payload: VerifyPaymentRequest,
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> dict[str, str]:
    """Verify Razorpay client checkout payment signature."""
    payment = await db.scalar(
        select(Payment).where(Payment.provider_order_id == payload.razorpay_order_id)
    )
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    order = await db.scalar(select(Order).where(Order.id == payment.order_id))
    if order is None or (order.buyer_id != current_user.id and current_user.role != "admin"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")

    signed_data = f"{payload.razorpay_order_id}|{payload.razorpay_payment_id}".encode()
    if not verify_hmac_signature(
        signed_data, payload.razorpay_signature, settings.razorpay_key_secret
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid payment signature",
        )

    payment.provider_payment_id = payload.razorpay_payment_id
    payment.status = "captured"
    if order.status == "pending":
        order.status = "paid"
    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="payment.verified",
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
    return {"status": "paid", "order_number": order.order_number}


@router.post("/webhooks/razorpay")
async def razorpay_webhook(
    request: Request,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
    x_razorpay_signature: Annotated[str | None, Header()] = None,
    x_razorpay_event_id: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Process signature-verified idempotent Razorpay webhook events."""
    raw_body = await request.body()
    try:
        parsed: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed webhook JSON payload",
        ) from exc

    outcome = await process_razorpay_webhook(
        db,
        redis,
        settings,
        raw_body=raw_body,
        signature=x_razorpay_signature,
        event_id=x_razorpay_event_id,
        payload=parsed,
    )
    return {"status": outcome}
