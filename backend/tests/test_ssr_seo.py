"""Tests for Jinja2 SSR buyer pages, JSON-LD, OpenGraph, hreflang, sitemap, and robots."""

from datetime import UTC, datetime

import pytest
from app.core.db import new_uuid7
from app.models import Listing, User
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_ssr_marketplace_product_sitemap_and_robots(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    seller = User(
        id=new_uuid7(),
        role="seller",
        phone="+919899999999",
        full_name="SSR Artisan",
    )
    db_session.add(seller)
    await db_session.flush()

    published = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        slug="madurai-sungudi-saree-ssr",
        status="published",
        source_language="ta",
        title_en="Madurai Sungudi Cotton Saree",
        title_hi="मदुरै सुंगुडी कॉटन साड़ी",
        title_ta="மதுரை சுங்குடி பருத்தி புடவை",
        description_en="Hand-tied resist-dyed cotton saree from Madurai.",
        description_ta="மதுரையில் கையால் சாயமிடப்பட்ட பாரம்பரிய சுங்குடி பருத்திப் புடவை.",
        tags_ta=["சுங்குடி", "பருத்தி"],
        seo_meta={"meta_title": "Madurai Sungudi | KalaSaarthi"},
        price_paise=245000,
        stock_qty=7,
        published_at=datetime.now(UTC),
    )
    draft = Listing(
        id=new_uuid7(),
        seller_id=seller.id,
        slug="unpublished-draft-item",
        status="draft",
        source_language="en",
        title_en="Secret Draft",
        price_paise=10000,
    )
    db_session.add_all([published, draft])
    await db_session.commit()

    # 1. SSR Marketplace home
    home = await client.get("/?lang=ta")
    assert home.status_code == 200
    assert "Content-Security-Policy" in home.headers
    assert "nonce-" in home.headers["Content-Security-Policy"]
    assert "மதுரை சுங்குடி பருத்தி புடவை" in home.text
    assert 'hreflang="ta"' in home.text
    assert "Secret Draft" not in home.text

    # 2. SSR Product detail page with JSON-LD, OpenGraph, hreflang
    prod = await client.get("/products/madurai-sungudi-saree-ssr?lang=ta")
    assert prod.status_code == 200
    assert '<script type="application/ld+json"' in prod.text
    assert '"@type": "Product"' in prod.text
    assert '"priceCurrency": "INR"' in prod.text
    assert '"price": "2450.00"' in prod.text
    assert 'property="og:type" content="product"' in prod.text
    assert 'hreflang="hi"' in prod.text
    assert 'hreflang="x-default"' in prod.text

    # Draft returns 404
    assert (await client.get("/products/unpublished-draft-item")).status_code == 404

    # 3. Sitemap XML
    sitemap = await client.get("/sitemap.xml")
    assert sitemap.status_code == 200
    assert "application/xml" in sitemap.headers["content-type"]
    assert "madurai-sungudi-saree-ssr" in sitemap.text
    assert "unpublished-draft-item" not in sitemap.text

    # 4. Robots.txt
    robots = await client.get("/robots.txt")
    assert robots.status_code == 200
    assert "Sitemap:" in robots.text
    assert "Disallow: /api/" in robots.text
