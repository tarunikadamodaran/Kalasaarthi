"""Tests for categories, listings CRUD, optimistic locking, and atomic stock decrement."""

import asyncio
from io import BytesIO
from uuid import UUID

import httpx
import pytest
from app.core.config import Settings
from app.core.db import create_engine_and_sessionmaker, new_uuid7
from app.core.security import create_access_token
from app.models import User
from app.modules.listings.service import decrement_stock_atomic
from httpx import AsyncClient
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession


def _sample_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (400, 400), (40, 120, 180)).save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.asyncio
async def test_listings_crud_optimistic_lock_and_publish(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    admin = User(id=new_uuid7(), role="admin", email="catadmin@example.com", full_name="Admin")
    seller = User(id=new_uuid7(), role="seller", phone="+919844444444", full_name="Craft Seller")
    other = User(id=new_uuid7(), role="seller", phone="+919855555555", full_name="Other Seller")
    db_session.add_all([admin, seller, other])
    await db_session.commit()

    admin_tok = create_access_token(user_id=admin.id, role="admin", settings=test_settings)
    seller_tok = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    other_tok = create_access_token(user_id=other.id, role="seller", settings=test_settings)
    admin_hdr = {"Authorization": f"Bearer {admin_tok}"}
    seller_hdr = {"Authorization": f"Bearer {seller_tok}"}
    other_hdr = {"Authorization": f"Bearer {other_tok}"}

    cat_resp = await client.post(
        "/api/v1/categories",
        json={
            "slug": "handloom",
            "name_en": "Handloom",
            "name_hi": "हैंडलूम",
            "name_ta": "கைத்தறி",
        },
        headers=admin_hdr,
    )
    assert cat_resp.status_code == 201
    category_id = cat_resp.json()["id"]

    # Upload and confirm image first
    png = _sample_png()
    presign = await client.post(
        "/api/v1/media/presign",
        json={"media_type": "image", "content_type": "image/png", "byte_size": len(png)},
        headers=seller_hdr,
    )
    media_id = presign.json()["media_id"]
    async with httpx.AsyncClient() as s3_http:
        await s3_http.put(
            presign.json()["upload_url"],
            content=png,
            headers={"Content-Type": "image/png"},
        )
    await client.post(f"/api/v1/media/{media_id}/confirm", headers=seller_hdr)

    # Create draft listing
    draft_resp = await client.post(
        "/api/v1/listings",
        json={
            "category_id": category_id,
            "source_language": "en",
            "title_en": "Kanchipuram Silk Saree",
            "description_en": "Woven on traditional pit loom with pure mulberry silk.",
            "price_paise": 850000,
            "stock_qty": 3,
            "media_ids": [media_id],
        },
        headers=seller_hdr,
    )
    assert draft_resp.status_code == 201
    listing = draft_resp.json()
    listing_id = listing["id"]
    assert listing["version"] == 1
    assert len(listing["media"]) == 1

    # Other seller cannot edit
    forbidden = await client.patch(
        f"/api/v1/listings/{listing_id}",
        json={"version": 1, "price_paise": 100},
        headers=other_hdr,
    )
    assert forbidden.status_code == 403

    # Optimistic update succeeds, then stale version returns 409
    patched = await client.patch(
        f"/api/v1/listings/{listing_id}",
        json={"version": 1, "price_paise": 900000},
        headers=seller_hdr,
    )
    assert patched.status_code == 200
    assert patched.json()["version"] == 2

    stale = await client.patch(
        f"/api/v1/listings/{listing_id}",
        json={"version": 1, "price_paise": 910000},
        headers=seller_hdr,
    )
    assert stale.status_code == 409

    # Publish listing
    pub = await client.post(f"/api/v1/listings/{listing_id}/publish", headers=seller_hdr)
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"

    public_list = await client.get("/api/v1/listings")
    assert public_list.status_code == 200
    assert len(public_list.json()) == 1

    detail = await client.get(f"/api/v1/listings/{pub.json()['slug']}")
    assert detail.status_code == 200
    assert detail.json()["price_paise"] == 900000

    mine = await client.get("/api/v1/listings/mine", headers=seller_hdr)
    assert mine.status_code == 200
    assert len(mine.json()) == 1

    deleted = await client.delete(f"/api/v1/listings/{listing_id}", headers=seller_hdr)
    assert deleted.status_code == 204
    assert (await client.get(f"/api/v1/listings/{pub.json()['slug']}")).status_code == 404


@pytest.mark.asyncio
async def test_atomic_stock_decrement_prevents_oversell(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    seller = User(id=new_uuid7(), role="seller", phone="+919866666666", full_name="Stock Seller")
    db_session.add(seller)
    await db_session.commit()

    seller_tok = create_access_token(user_id=seller.id, role="seller", settings=test_settings)
    seller_hdr = {"Authorization": f"Bearer {seller_tok}"}
    png = _sample_png()
    presign = await client.post(
        "/api/v1/media/presign",
        json={"media_type": "image", "content_type": "image/png", "byte_size": len(png)},
        headers=seller_hdr,
    )
    media_id = presign.json()["media_id"]
    async with httpx.AsyncClient() as s3_http:
        await s3_http.put(
            presign.json()["upload_url"],
            content=png,
            headers={"Content-Type": "image/png"},
        )
    await client.post(f"/api/v1/media/{media_id}/confirm", headers=seller_hdr)

    draft = await client.post(
        "/api/v1/listings",
        json={
            "source_language": "en",
            "title_en": "Channapatna Wooden Toy",
            "price_paise": 50000,
            "stock_qty": 2,
            "media_ids": [media_id],
        },
        headers=seller_hdr,
    )
    listing_id = UUID(draft.json()["id"])
    await client.post(f"/api/v1/listings/{listing_id}/publish", headers=seller_hdr)

    engine, session_factory = create_engine_and_sessionmaker(test_settings.database_url)
    try:

        async def _try_buy() -> int | None:
            async with session_factory() as s:
                res = await decrement_stock_atomic(s, listing_id=listing_id, quantity=2)
                await s.commit()
                return res

        r1, r2 = await asyncio.gather(_try_buy(), _try_buy())
        # Exactly one transaction wins stock (returns 0), the other fails (returns None)
        assert sorted([x for x in (r1, r2) if x is not None]) == [0]
        assert (r1 is None) ^ (r2 is None)
    finally:
        await engine.dispose()
