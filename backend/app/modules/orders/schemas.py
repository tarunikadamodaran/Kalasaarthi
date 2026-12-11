"""Pydantic schemas for shopping cart, checkout, and order lifecycle."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.modules.orders.pincode import validate_indian_pincode


class CartItemAdd(BaseModel):
    """Add or update quantity in buyer cart."""

    listing_id: UUID
    quantity: int = Field(ge=1, le=50)


class CartLineOut(BaseModel):
    """Single item in buyer cart with current live price and availability."""

    listing_id: UUID
    slug: str
    title_en: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int
    available_stock: int


class CartOut(BaseModel):
    """Shopping cart summary."""

    items: list[CartLineOut]
    total_paise: int
    currency: str = "INR"


class CheckoutItemInput(BaseModel):
    """Explicit line item when checking out directly without prior cart state."""

    listing_id: UUID
    quantity: int = Field(ge=1, le=50)


class CheckoutRequest(BaseModel):
    """Checkout payload with Indian PIN code and idempotency key."""

    shipping_name: str = Field(min_length=2, max_length=120)
    shipping_phone: str = Field(min_length=8, max_length=20)
    shipping_address: str = Field(min_length=5, max_length=500)
    shipping_pincode: str
    items: list[CheckoutItemInput] | None = None
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)

    @field_validator("shipping_pincode")
    @classmethod
    def _check_pin(cls, value: str) -> str:
        return validate_indian_pincode(value)


class OrderItemOut(BaseModel):
    """Order line item output."""

    id: UUID
    listing_id: UUID
    seller_id: UUID
    quantity: int
    unit_price_paise: int
    line_total_paise: int


class PaymentSummaryOut(BaseModel):
    """Payment summary attached to order."""

    id: UUID
    provider: str
    provider_order_id: str
    provider_payment_id: str | None
    amount_paise: int
    currency: str
    status: str


class OrderOut(BaseModel):
    """Full order representation."""

    id: UUID
    buyer_id: UUID
    order_number: str
    status: str
    total_paise: int
    currency: str
    shipping_name: str
    shipping_phone: str
    shipping_address: str
    shipping_pincode: str
    postal_zone: str
    items: list[OrderItemOut]
    payment: PaymentSummaryOut | None
    created_at: datetime


class OrderTransitionRequest(BaseModel):
    """Order state transition request."""

    target_status: Literal["confirmed", "shipped", "delivered", "cancelled", "refunded"]
