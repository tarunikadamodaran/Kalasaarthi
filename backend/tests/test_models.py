"""Database schema, constraints, and model tests against PostgreSQL 16."""

from uuid import UUID

import pytest
from app.core.db import new_uuid7
from app.models import Category, Listing, User
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import ensure_extensions


@pytest.mark.asyncio
async def test_extensions_and_uuidv7_user_listing_roundtrip(db_session: AsyncSession) -> None:
    await ensure_extensions(db_session)

    seller_id = new_uuid7()
    assert isinstance(seller_id, UUID)
    assert seller_id.version == 7

    seller = User(
        id=seller_id,
        role="seller",
        phone="+919876543210",
        full_name="Lakshmi Devi",
        preferred_language="ta",
    )
    category = Category(
        id=new_uuid7(),
        slug="terracotta",
        name_en="Terracotta",
        name_hi="टेराकोटा",
        name_ta="சுடுமண்",
    )
    db_session.add_all([seller, category])
    await db_session.flush()

    listing = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        category_id=category.id,
        slug="handmade-terracotta-lamp",
        status="draft",
        source_language="ta",
        title_ta="கையால் செய்யப்பட்ட சுடுமண் விளக்கு",
        title_en="Handmade Terracotta Lamp",
        price_paise=45000,
        stock_qty=5,
    )
    db_session.add(listing)
    await db_session.flush()

    fetched = await db_session.scalar(select(Listing).where(Listing.id == listing.id))
    assert fetched is not None
    assert fetched.version == 1
    assert fetched.currency == "INR"
    assert fetched.deleted_at is None


@pytest.mark.asyncio
async def test_listing_stock_cannot_be_negative(db_session: AsyncSession) -> None:
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919876543211",
        full_name="Ramesh Kumar",
        preferred_language="hi",
    )
    db_session.add(seller)
    await db_session.flush()

    bad_listing = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        slug="invalid-stock-item",
        price_paise=1000,
        stock_qty=-1,
    )
    db_session.add(bad_listing)
    with pytest.raises(IntegrityError):
        await db_session.flush()
