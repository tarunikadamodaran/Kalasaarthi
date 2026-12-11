"""Cart, checkout, order management, and invoice PDF endpoints."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.models import Order, OrderItem
from app.modules.auth.dependencies import AppSettings, CurrentUser, DbSession, RedisClient
from app.modules.orders.invoice import render_invoice_pdf
from app.modules.orders.schemas import (
    CartItemAdd,
    CartOut,
    CheckoutRequest,
    OrderOut,
    OrderTransitionRequest,
)
from app.modules.orders.service import (
    add_to_cart,
    checkout_order,
    get_cart,
    remove_from_cart,
    serialize_order,
    transition_order_status,
)

router = APIRouter(prefix="/api/v1", tags=["orders"])


@router.get("/cart", response_model=CartOut)
async def fetch_cart(
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
) -> CartOut:
    """Fetch authenticated buyer's cart."""
    return await get_cart(db, redis, user_id=current_user.id)


@router.post("/cart/items", response_model=CartOut)
async def upsert_cart_item(
    payload: CartItemAdd,
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
) -> CartOut:
    """Add or update quantity of a listing in cart."""
    return await add_to_cart(
        db,
        redis,
        user_id=current_user.id,
        listing_id=payload.listing_id,
        quantity=payload.quantity,
    )


@router.delete("/cart/items/{listing_id}", response_model=CartOut)
async def delete_cart_item(
    listing_id: UUID,
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
) -> CartOut:
    """Remove an item from cart."""
    return await remove_from_cart(
        db,
        redis,
        user_id=current_user.id,
        listing_id=listing_id,
    )


@router.post("/orders/checkout", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
async def checkout(
    payload: CheckoutRequest,
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> OrderOut:
    """Create order atomically with stock decrement and Razorpay order creation."""
    return await checkout_order(db, redis, settings, buyer=current_user, payload=payload)


@router.get("/orders", response_model=list[OrderOut])
async def list_my_orders(
    current_user: CurrentUser,
    db: DbSession,
) -> list[OrderOut]:
    """List orders placed by the current buyer."""
    rows = (
        await db.scalars(
            select(Order)
            .where(Order.buyer_id == current_user.id, Order.deleted_at.is_(None))
            .order_by(Order.created_at.desc())
        )
    ).all()
    return [await serialize_order(db, row) for row in rows]


@router.get("/orders/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> OrderOut:
    """Retrieve single order if caller is buyer, involved seller, or admin."""
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.deleted_at.is_(None)))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.buyer_id != current_user.id and current_user.role != "admin":
        seller_item = await db.scalar(
            select(OrderItem).where(
                OrderItem.order_id == order.id, OrderItem.seller_id == current_user.id
            )
        )
        if seller_item is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return await serialize_order(db, order)


@router.post("/orders/{order_id}/transition", response_model=OrderOut)
async def transition_order(
    order_id: UUID,
    payload: OrderTransitionRequest,
    current_user: CurrentUser,
    db: DbSession,
    redis: RedisClient,
) -> OrderOut:
    """Advance or cancel an order according to the state machine."""
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.deleted_at.is_(None)))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return await transition_order_status(
        db,
        redis,
        order=order,
        actor=current_user,
        target_status=payload.target_status,
    )


@router.get("/orders/{order_id}/invoice.pdf")
async def download_invoice_pdf(
    order_id: UUID,
    current_user: CurrentUser,
    db: DbSession,
) -> Response:
    """Generate and stream downloadable PDF invoice for an order."""
    order = await db.scalar(select(Order).where(Order.id == order_id, Order.deleted_at.is_(None)))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    if order.buyer_id != current_user.id and current_user.role != "admin":
        seller_item = await db.scalar(
            select(OrderItem).where(
                OrderItem.order_id == order.id, OrderItem.seller_id == current_user.id
            )
        )
        if seller_item is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    items = (await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id))).all()
    pdf_bytes = render_invoice_pdf(order, list(items))
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="invoice-{order.order_number}.pdf"'},
    )
