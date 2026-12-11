"""Categories and listings REST endpoints."""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import new_uuid7
from app.models import Category, Listing, ListingMedia, User
from app.modules.auth.dependencies import (
    AppSettings,
    DbSession,
    RedisClient,
    require_roles,
)
from app.modules.auth.service import write_audit_log
from app.modules.listings.schemas import (
    CategoryCreate,
    CategoryOut,
    ListingCreate,
    ListingMediaSummary,
    ListingOut,
    ListingUpdate,
)
from app.modules.listings.service import (
    create_listing,
    publish_listing,
    update_listing,
)
from app.modules.search.service import invalidate_search_cache

router = APIRouter(prefix="/api/v1", tags=["listings"])

SellerOrAdmin = Annotated[User, Depends(require_roles("seller", "admin"))]
AdminUser = Annotated[User, Depends(require_roles("admin"))]


async def _serialize_listing(db: AsyncSession, listing: Listing) -> ListingOut:
    media_rows = (
        await db.scalars(
            select(ListingMedia)
            .where(
                ListingMedia.listing_id == listing.id,
                ListingMedia.deleted_at.is_(None),
            )
            .order_by(ListingMedia.sort_order.asc(), ListingMedia.created_at.asc())
        )
    ).all()
    return ListingOut(
        id=listing.id,
        seller_id=listing.seller_id,
        category_id=listing.category_id,
        slug=listing.slug,
        status=listing.status,
        version=listing.version,
        source_language=listing.source_language,
        title_en=listing.title_en,
        title_hi=listing.title_hi,
        title_ta=listing.title_ta,
        description_en=listing.description_en,
        description_hi=listing.description_hi,
        description_ta=listing.description_ta,
        tags_en=listing.tags_en,
        tags_hi=listing.tags_hi,
        tags_ta=listing.tags_ta,
        seo_meta=listing.seo_meta,
        price_paise=listing.price_paise,
        currency=listing.currency,
        stock_qty=listing.stock_qty,
        published_at=listing.published_at,
        created_at=listing.created_at,
        updated_at=listing.updated_at,
        media=[
            ListingMediaSummary(
                id=m.id,
                media_type=m.media_type,
                object_key=m.object_key,
                blurhash=m.blurhash,
                width=m.width,
                height=m.height,
                variants=m.variants,
                status=m.status,
            )
            for m in media_rows
        ],
    )


@router.get("/categories", response_model=list[CategoryOut])
async def list_categories(db: DbSession) -> list[CategoryOut]:
    """List all active product categories."""
    rows = (
        await db.scalars(
            select(Category).where(Category.deleted_at.is_(None)).order_by(Category.name_en.asc())
        )
    ).all()
    return [
        CategoryOut(
            id=c.id,
            slug=c.slug,
            name_en=c.name_en,
            name_hi=c.name_hi,
            name_ta=c.name_ta,
            parent_id=c.parent_id,
        )
        for c in rows
    ]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreate,
    _: AdminUser,
    db: DbSession,
) -> CategoryOut:
    """Create a product category (admin only)."""
    existing = await db.scalar(select(Category).where(Category.slug == payload.slug))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category slug already exists",
        )
    cat = Category(
        id=new_uuid7(),
        slug=payload.slug,
        name_en=payload.name_en.strip(),
        name_hi=payload.name_hi.strip(),
        name_ta=payload.name_ta.strip(),
        parent_id=payload.parent_id,
    )
    db.add(cat)
    await db.commit()
    await db.refresh(cat)
    return CategoryOut(
        id=cat.id,
        slug=cat.slug,
        name_en=cat.name_en,
        name_hi=cat.name_hi,
        name_ta=cat.name_ta,
        parent_id=cat.parent_id,
    )


@router.get("/listings", response_model=list[ListingOut])
async def list_published_listings(
    db: DbSession,
    category_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ListingOut]:
    """Browse published marketplace listings."""
    stmt = select(Listing).where(Listing.status == "published", Listing.deleted_at.is_(None))
    if category_id is not None:
        stmt = stmt.where(Listing.category_id == category_id)
    rows = (
        await db.scalars(stmt.order_by(Listing.published_at.desc()).limit(limit).offset(offset))
    ).all()
    return [await _serialize_listing(db, row) for row in rows]


@router.get("/listings/mine", response_model=list[ListingOut])
async def list_my_listings(
    current_user: SellerOrAdmin,
    db: DbSession,
) -> list[ListingOut]:
    """List all non-deleted listings owned by the authenticated seller."""
    rows = (
        await db.scalars(
            select(Listing)
            .where(Listing.seller_id == current_user.id, Listing.deleted_at.is_(None))
            .order_by(Listing.created_at.desc())
        )
    ).all()
    return [await _serialize_listing(db, row) for row in rows]


@router.get("/listings/{slug}", response_model=ListingOut)
async def get_listing_by_slug(
    slug: str,
    db: DbSession,
) -> ListingOut:
    """Retrieve a published listing by slug."""
    listing = await db.scalar(
        select(Listing).where(
            Listing.slug == slug,
            Listing.status == "published",
            Listing.deleted_at.is_(None),
        )
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    return await _serialize_listing(db, listing)


@router.post("/listings", response_model=ListingOut, status_code=status.HTTP_201_CREATED)
async def create_draft_listing(
    payload: ListingCreate,
    current_user: SellerOrAdmin,
    db: DbSession,
    settings: AppSettings,
) -> ListingOut:
    """Create a draft listing owned by the authenticated seller."""
    listing = await create_listing(
        db,
        seller=current_user,
        payload=payload,
        onnx_model_path=settings.embedding_onnx_model_path,
    )
    return await _serialize_listing(db, listing)


@router.patch("/listings/{listing_id}", response_model=ListingOut)
async def patch_listing(
    listing_id: UUID,
    payload: ListingUpdate,
    current_user: SellerOrAdmin,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> ListingOut:
    """Edit listing fields with optimistic version check."""
    listing = await db.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.deleted_at.is_(None))
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    if listing.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not listing owner")
    updated = await update_listing(
        db,
        listing=listing,
        actor=current_user,
        payload=payload,
        redis=redis,
        settings=settings,
    )
    return await _serialize_listing(db, updated)


@router.post("/listings/{listing_id}/publish", response_model=ListingOut)
async def publish_seller_listing(
    listing_id: UUID,
    current_user: SellerOrAdmin,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> ListingOut:
    """Publish a reviewed draft listing to the live marketplace."""
    listing = await db.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.deleted_at.is_(None))
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    if listing.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not listing owner")
    published = await publish_listing(
        db,
        listing=listing,
        actor=current_user,
        redis=redis,
        settings=settings,
    )
    return await _serialize_listing(db, published)


@router.delete("/listings/{listing_id}", status_code=status.HTTP_204_NO_CONTENT)
async def soft_delete_listing(
    listing_id: UUID,
    current_user: SellerOrAdmin,
    db: DbSession,
    redis: RedisClient,
) -> None:
    """Soft-delete and archive a listing."""
    listing = await db.scalar(
        select(Listing).where(Listing.id == listing_id, Listing.deleted_at.is_(None))
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Listing not found")
    if listing.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not listing owner")
    listing.status = "archived"
    listing.deleted_at = datetime.now(UTC)
    await write_audit_log(
        db,
        actor_id=current_user.id,
        action="listing.deleted",
        resource_type="listing",
        resource_id=str(listing.id),
    )
    await db.commit()
    await invalidate_search_cache(redis)
