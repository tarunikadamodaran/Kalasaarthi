"""Listings business logic including optimistic locking and atomic stock decrement."""

import re
import secrets
from datetime import UTC, datetime
from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import new_uuid7
from app.models import Listing, ListingMedia, User
from app.modules.auth.service import write_audit_log
from app.modules.listings.schemas import ListingCreate, ListingUpdate
from app.modules.realtime.service import publish_realtime_event
from app.modules.search.embeddings import build_listing_search_text, get_embedding_provider
from app.modules.search.service import invalidate_search_cache


def make_slug(title: str) -> str:
    """Create a URL-safe unique slug with short random entropy."""
    ascii_part = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
    base = ascii_part or "craft-item"
    return f"{base}-{secrets.token_hex(4)}"


async def attach_media_to_listing(
    db: AsyncSession,
    *,
    listing_id: UUID,
    seller_id: UUID,
    media_ids: list[UUID],
) -> None:
    """Bind validated seller-owned media objects to a listing."""
    if not media_ids:
        return
    rows = (
        await db.scalars(
            select(ListingMedia).where(
                ListingMedia.id.in_(media_ids),
                ListingMedia.deleted_at.is_(None),
            )
        )
    ).all()
    by_id = {m.id: m for m in rows}
    for idx, media_id in enumerate(media_ids):
        media = by_id.get(media_id)
        if media is None or media.uploader_id != seller_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Media {media_id} not found or not owned by seller",
            )
        media.listing_id = listing_id
        media.sort_order = idx


def _refresh_listing_embedding(listing: Listing, onnx_model_path: str = "") -> None:
    text = build_listing_search_text(
        title_en=listing.title_en,
        title_hi=listing.title_hi,
        title_ta=listing.title_ta,
        description_en=listing.description_en,
        description_hi=listing.description_hi,
        description_ta=listing.description_ta,
        tags_en=listing.tags_en,
        tags_hi=listing.tags_hi,
        tags_ta=listing.tags_ta,
    )
    listing.embedding = get_embedding_provider(onnx_model_path).embed(text)


async def create_listing(
    db: AsyncSession,
    *,
    seller: User,
    payload: ListingCreate,
    onnx_model_path: str = "",
) -> Listing:
    """Create a new draft listing."""
    seed_title = payload.title_en or payload.title_hi or payload.title_ta or "artisan-craft"
    listing = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        category_id=payload.category_id,
        slug=make_slug(seed_title),
        status="draft",
        version=1,
        source_language=payload.source_language,
        title_en=payload.title_en.strip(),
        title_hi=payload.title_hi.strip(),
        title_ta=payload.title_ta.strip(),
        description_en=payload.description_en.strip(),
        description_hi=payload.description_hi.strip(),
        description_ta=payload.description_ta.strip(),
        tags_en=payload.tags_en,
        tags_hi=payload.tags_hi,
        tags_ta=payload.tags_ta,
        seo_meta=payload.seo_meta,
        price_paise=payload.price_paise,
        stock_qty=payload.stock_qty,
    )
    _refresh_listing_embedding(listing, onnx_model_path)
    db.add(listing)
    await db.flush()
    await attach_media_to_listing(
        db,
        listing_id=listing.id,
        seller_id=seller.id,
        media_ids=payload.media_ids,
    )
    await write_audit_log(
        db,
        actor_id=seller.id,
        action="listing.created",
        resource_type="listing",
        resource_id=str(listing.id),
    )
    await db.commit()
    await db.refresh(listing)
    return listing


async def update_listing(
    db: AsyncSession,
    *,
    listing: Listing,
    actor: User,
    payload: ListingUpdate,
    redis: Redis | None = None,
    settings: Settings | None = None,
) -> Listing:
    """Update listing fields using optimistic concurrency version control."""
    if listing.version != payload.version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Listing version conflict (expected {listing.version}, got {payload.version})",
        )

    old_price = listing.price_paise
    old_stock = listing.stock_qty

    updates = payload.model_dump(exclude_unset=True, exclude={"version"})
    for field, value in updates.items():
        if isinstance(value, str) and field not in {"status"}:
            value = value.strip()
        setattr(listing, field, value)

    _refresh_listing_embedding(listing, settings.embedding_onnx_model_path if settings else "")
    listing.version += 1
    await write_audit_log(
        db,
        actor_id=actor.id,
        action="listing.updated",
        resource_type="listing",
        resource_id=str(listing.id),
        metadata={"version": listing.version},
    )
    await db.commit()
    await db.refresh(listing)

    if redis is not None:
        await invalidate_search_cache(redis)
        if listing.status == "published":
            if listing.price_paise != old_price:
                await publish_realtime_event(
                    redis,
                    event_type="price.updated",
                    payload={
                        "listing_id": str(listing.id),
                        "slug": listing.slug,
                        "price_paise": listing.price_paise,
                    },
                )
            if listing.stock_qty != old_stock:
                await publish_realtime_event(
                    redis,
                    event_type="inventory.updated",
                    payload={
                        "listing_id": str(listing.id),
                        "slug": listing.slug,
                        "stock_qty": listing.stock_qty,
                    },
                )
    return listing


async def publish_listing(
    db: AsyncSession,
    *,
    listing: Listing,
    actor: User,
    redis: Redis | None = None,
    settings: Settings | None = None,
) -> Listing:
    """Publish a draft listing after verifying required title, price, and ready image."""
    source_title = getattr(listing, f"title_{listing.source_language}", "")
    if not source_title.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Listing must have a title in its source language before publishing",
        )
    if listing.price_paise <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Listing price must be greater than zero before publishing",
        )
    ready_image = await db.scalar(
        select(ListingMedia).where(
            ListingMedia.listing_id == listing.id,
            ListingMedia.media_type == "image",
            ListingMedia.status == "ready",
            ListingMedia.deleted_at.is_(None),
        )
    )
    if ready_image is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Listing requires at least one confirmed image before publishing",
        )

    _refresh_listing_embedding(listing, settings.embedding_onnx_model_path if settings else "")
    listing.status = "published"
    if listing.published_at is None:
        listing.published_at = datetime.now(UTC)
    listing.version += 1

    await write_audit_log(
        db,
        actor_id=actor.id,
        action="listing.published",
        resource_type="listing",
        resource_id=str(listing.id),
    )
    await db.commit()
    await db.refresh(listing)
    if redis is not None:
        await invalidate_search_cache(redis)
        await publish_realtime_event(
            redis,
            event_type="listing.published",
            payload={
                "listing_id": str(listing.id),
                "slug": listing.slug,
                "price_paise": listing.price_paise,
                "stock_qty": listing.stock_qty,
            },
        )
    return listing


async def decrement_stock_atomic(
    db: AsyncSession,
    *,
    listing_id: UUID,
    quantity: int,
) -> int | None:
    """Atomically decrement stock only if sufficient inventory exists.

    Returns the new stock_qty on success, or None if stock is insufficient or unavailable.
    """
    if quantity <= 0:
        raise ValueError("Quantity must be positive")
    stmt = (
        update(Listing)
        .where(
            Listing.id == listing_id,
            Listing.deleted_at.is_(None),
            Listing.status == "published",
            Listing.stock_qty >= quantity,
        )
        .values(stock_qty=Listing.stock_qty - quantity, version=Listing.version + 1)
        .returning(Listing.stock_qty)
    )
    return await db.scalar(stmt)
