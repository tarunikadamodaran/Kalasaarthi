"""Tests for PIN validation, cart, checkout, order state machine, webhooks, and invoice PDF."""

import hashlib
import hmac
import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.security import create_access_token
from app.models import Listing, User
from app.modules.orders.pincode import get_postal_zone, validate_indian_pincode
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _sign_webhook(body_bytes: bytes, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def test_indian_pincode_validation_and_zones() -> None:
    assert validate_indian_pincode(" 600001 ") == "600001"
    assert "Tamil Nadu" in get_postal_zone("600001")
    assert "Delhi" in get_postal_zone("110001")
    for invalid in ("012345", "12345", "60000A", "1234567"):
        with pytest.raises(ValueError):
            validate_indian_pincode(invalid)


@pytest.mark.asyncio
async def test_cart_checkout_webhook_invoice_and_state_machine(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    test_settings.razorpay_webhook_secret = "test_webhook_secret_123"
    test_settings.razorpay_key_secret = "test_key_secret_123"

    seller = User(id=new_uuid7(), role="seller", phone="+919801010101", full_name="Craft Seller")
    buyer = User(id=new_uuid7(), role="buyer", email="shop@example.com", full_name="Craft Buyer")
    db_session.add_all([seller, buyer])
    await db_session.flush()

    listing = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        slug="bronze-nataraja-commerce",
        status="published",
        source_language="ta",
        title_en="Swamimalai Bronze Idol",
        price_paise=125000,
        stock_qty=3,
        published_at=datetime.now(UTC),
    )
    listing_id = listing.id
    db_session.add(listing)
    await db_session.commit()

    buyer_tok = create_access_token(user_id=buyer.id, role="buyer", settings=test_settings)
    seller_tok = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    buyer_hdr = {"Authorization": f"Bearer {buyer_tok}"}
    seller_hdr = {"Authorization": f"Bearer {seller_tok}"}

    # 1. Cart operations
    add_cart = await client.post(
        "/api/v1/cart/items",
        json={"listing_id": str(listing.id), "quantity": 2},
        headers=buyer_hdr,
    )
    assert add_cart.status_code == 200
    assert add_cart.json()["total_paise"] == 250000

    # 2. Reject invalid Indian PIN code
    bad_pin = await client.post(
        "/api/v1/orders/checkout",
        json={
            "shipping_name": "Priya",
            "shipping_phone": "+919800011122",
            "shipping_address": "12 Gandhi Road, Chennai",
            "shipping_pincode": "000111",
        },
        headers=buyer_hdr,
    )
    assert bad_pin.status_code == 422

    # 3. Checkout atomically decrements stock & creates Razorpay test order
    checkout = await client.post(
        "/api/v1/orders/checkout",
        json={
            "shipping_name": "Priya",
            "shipping_phone": "+919800011122",
            "shipping_address": "12 Gandhi Road, Chennai",
            "shipping_pincode": "600001",
            "idempotency_key": "checkout-idem-0001",
        },
        headers=buyer_hdr,
    )
    assert checkout.status_code == 201
    order = checkout.json()
    order_id = order["id"]
    rp_order_id = order["payment"]["provider_order_id"]
    assert order["status"] == "pending"
    assert order["total_paise"] == 250000
    assert "Tamil Nadu" in order["postal_zone"]

    # Idempotent repeat returns same order without double stock decrement
    checkout_dup = await client.post(
        "/api/v1/orders/checkout",
        json={
            "shipping_name": "Priya",
            "shipping_phone": "+919800011122",
            "shipping_address": "12 Gandhi Road, Chennai",
            "shipping_pincode": "600001",
            "idempotency_key": "checkout-idem-0001",
        },
        headers=buyer_hdr,
    )
    assert checkout_dup.status_code == 201
    assert checkout_dup.json()["id"] == order_id

    # Verify stock dropped from 3 -> 1
    db_session.expire_all()
    updated_listing = await db_session.scalar(select(Listing).where(Listing.id == listing_id))
    assert updated_listing is not None
    assert updated_listing.stock_qty == 1

    # 4. Webhook signature rejection and idempotent capture
    webhook_payload = {
        "event": "payment.captured",
        "payload": {"payment": {"entity": {"id": "pay_test_999", "order_id": rp_order_id}}},
    }
    raw_bytes = json.dumps(webhook_payload).encode("utf-8")

    from app.main import create_app
    from httpx import ASGITransport

    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as wh_client,
    ):
        bad_sig = await wh_client.post(
            "/api/v1/payments/webhooks/razorpay",
            content=raw_bytes,
            headers={"X-Razorpay-Signature": "deadbeef", "X-Razorpay-Event-Id": "evt_1"},
        )
        assert bad_sig.status_code == 401

        good_sig = _sign_webhook(raw_bytes, test_settings.razorpay_webhook_secret)
        ok_wh = await wh_client.post(
            "/api/v1/payments/webhooks/razorpay",
            content=raw_bytes,
            headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_1"},
        )
        assert ok_wh.status_code == 200
        assert ok_wh.json()["status"] == "captured"

        dup_wh = await wh_client.post(
            "/api/v1/payments/webhooks/razorpay",
            content=raw_bytes,
            headers={"X-Razorpay-Signature": good_sig, "X-Razorpay-Event-Id": "evt_1"},
        )
        assert dup_wh.status_code == 200
        assert dup_wh.json()["status"] == "duplicate_ignored"

    # 5. State machine: paid -> confirmed -> shipped -> delivered (invalid skip fails 409)
    bad_jump = await client.post(
        f"/api/v1/orders/{order_id}/transition",
        json={"target_status": "delivered"},
        headers=seller_hdr,
    )
    assert bad_jump.status_code == 409

    for next_state in ("confirmed", "shipped", "delivered"):
        tr = await client.post(
            f"/api/v1/orders/{order_id}/transition",
            json={"target_status": next_state},
            headers=seller_hdr,
        )
        assert tr.status_code == 200
        assert tr.json()["status"] == next_state

    # 6. Download invoice PDF
    pdf_resp = await client.get(f"/api/v1/orders/{order_id}/invoice.pdf", headers=buyer_hdr)
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_failed_payment_webhook_restores_stock(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    test_settings.razorpay_webhook_secret = "wh_secret_fail_test"
    seller = User(id=new_uuid7(), role="seller", phone="+919802020202", full_name="Seller Two")
    buyer = User(id=new_uuid7(), role="buyer", email="b2@example.com", full_name="Buyer Two")
    db_session.add_all([seller, buyer])
    await db_session.flush()

    listing = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        slug="fail-restore-item",
        status="published",
        source_language="en",
        title_en="Kalamkari Wall Hanging",
        price_paise=80000,
        stock_qty=4,
        published_at=datetime.now(UTC),
    )
    listing_id = listing.id
    db_session.add(listing)
    await db_session.commit()

    buyer_tok = create_access_token(user_id=buyer.id, role="buyer", settings=test_settings)
    buyer_hdr = {"Authorization": f"Bearer {buyer_tok}"}
    checkout = await client.post(
        "/api/v1/orders/checkout",
        json={
            "shipping_name": "Arun",
            "shipping_phone": "+919811223344",
            "shipping_address": "MG Road, Bengaluru",
            "shipping_pincode": "560001",
            "items": [{"listing_id": str(listing.id), "quantity": 3}],
            "idempotency_key": "fail-restore-001",
        },
        headers=buyer_hdr,
    )
    assert checkout.status_code == 201
    rp_order_id = checkout.json()["payment"]["provider_order_id"]

    fail_payload = {
        "event": "payment.failed",
        "payload": {"payment": {"entity": {"id": "pay_fail_1", "order_id": rp_order_id}}},
    }
    raw = json.dumps(fail_payload).encode("utf-8")
    sig = _sign_webhook(raw, test_settings.razorpay_webhook_secret)

    from app.main import create_app
    from httpx import ASGITransport

    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as wh_client,
    ):
        resp = await wh_client.post(
            "/api/v1/payments/webhooks/razorpay",
            content=raw,
            headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_fail_1"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "failed"

    db_session.expire_all()
    restored = await db_session.scalar(select(Listing).where(Listing.id == listing_id))
    assert restored is not None
    assert restored.stock_qty == 4
    order_check = await client.get(
        f"/api/v1/orders/{UUID(checkout.json()['id'])}", headers=buyer_hdr
    )
    assert order_check.json()["status"] == "cancelled"
