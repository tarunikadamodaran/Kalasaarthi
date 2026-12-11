"""Server-rendered SEO product pages, sitemap.xml, robots.txt, and Vite SPA mount."""

import json
import secrets
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from app.models import Listing, ListingMedia
from app.modules.auth.dependencies import AppSettings, DbSession, RedisClient
from app.modules.media.router import StorageDep
from app.modules.search.service import search_listings

router = APIRouter(tags=["seo-ssr"])

_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"
_FRONTEND_DIST = Path(__file__).resolve().parents[4] / "frontend" / "dist"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


def _csp_headers(nonce: str, settings_base_url: str) -> dict[str, str]:
    csp = (
        "default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'nonce-{nonce}' 'unsafe-inline'; "
        "img-src 'self' data: blob: http: https:; "
        "media-src 'self' blob: http: https:; "
        "font-src 'self' data:; "
        f"connect-src 'self' {settings_base_url} http: https:; "
        "frame-ancestors 'none'; "
        "base-uri 'self';"
    )
    return {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }


def _pick_localized(listing: Listing, lang: str) -> tuple[str, str, list[str]]:
    title = (
        getattr(listing, f"title_{lang}", "")
        or listing.title_en
        or listing.title_hi
        or listing.title_ta
    )
    desc = (
        getattr(listing, f"description_{lang}", "")
        or listing.description_en
        or listing.description_hi
        or listing.description_ta
    )
    tags = getattr(listing, f"tags_{lang}", None) or listing.tags_en or []
    return title, desc, list(tags)


@router.get("/", response_class=HTMLResponse)
async def ssr_marketplace_home(
    request: Request,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
    storage: StorageDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    lang: Literal["en", "hi", "ta"] = "en",
) -> HTMLResponse:
    """Server-rendered crawlable marketplace home page."""
    nonce = secrets.token_urlsafe(16)
    search_res = await search_listings(db, redis, settings, q=q, limit=24)

    cards: list[dict[str, Any]] = []
    for hit in search_res.items:
        listing = await db.scalar(select(Listing).where(Listing.id == hit.id))
        if listing is None:
            continue
        title, _, _ = _pick_localized(listing, lang)
        media = await db.scalar(
            select(ListingMedia)
            .where(
                ListingMedia.listing_id == listing.id,
                ListingMedia.media_type == "image",
                ListingMedia.status == "ready",
                ListingMedia.deleted_at.is_(None),
            )
            .order_by(ListingMedia.sort_order.asc())
        )
        img_url = (
            await storage.generate_presigned_get(object_key=media.object_key)
            if media is not None
            else None
        )
        cards.append(
            {
                "slug": listing.slug,
                "title": title,
                "price_paise": listing.price_paise,
                "stock_qty": listing.stock_qty,
                "image_url": img_url,
            }
        )

    return templates.TemplateResponse(
        request=request,
        name="marketplace.html",
        context={
            "lang": lang,
            "query": q or "",
            "base_url": settings.app_base_url.rstrip("/"),
            "listings": cards,
            "csp_nonce": nonce,
        },
        headers=_csp_headers(nonce, settings.app_base_url),
    )


@router.get("/products/{slug}", response_class=HTMLResponse)
async def ssr_product_detail(
    slug: str,
    request: Request,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    lang: Literal["en", "hi", "ta"] = "en",
) -> HTMLResponse:
    """Server-rendered crawlable SEO product detail page with JSON-LD Product schema."""
    listing = await db.scalar(
        select(Listing).where(
            Listing.slug == slug,
            Listing.status == "published",
            Listing.deleted_at.is_(None),
        )
    )
    if listing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")

    title, description, tags = _pick_localized(listing, lang)
    media = await db.scalar(
        select(ListingMedia)
        .where(
            ListingMedia.listing_id == listing.id,
            ListingMedia.media_type == "image",
            ListingMedia.status == "ready",
            ListingMedia.deleted_at.is_(None),
        )
        .order_by(ListingMedia.sort_order.asc())
    )
    image_url = (
        await storage.generate_presigned_get(object_key=media.object_key)
        if media is not None
        else None
    )

    seo_title = str(listing.seo_meta.get("meta_title") or f"{title} | KalaSaarthi")
    seo_description = str(listing.seo_meta.get("meta_description") or description[:160] or title)
    availability = (
        "https://schema.org/InStock" if listing.stock_qty > 0 else "https://schema.org/OutOfStock"
    )
    json_ld_obj: dict[str, Any] = {
        "@context": "https://schema.org/",
        "@type": "Product",
        "name": title,
        "description": description,
        "sku": str(listing.id),
        "offers": {
            "@type": "Offer",
            "url": f"{settings.app_base_url.rstrip('/')}/products/{listing.slug}",
            "priceCurrency": listing.currency,
            "price": f"{listing.price_paise / 100:.2f}",
            "availability": availability,
        },
    }
    if image_url:
        json_ld_obj["image"] = [image_url]

    nonce = secrets.token_urlsafe(16)
    return templates.TemplateResponse(
        request=request,
        name="product_detail.html",
        context={
            "lang": lang,
            "base_url": settings.app_base_url.rstrip("/"),
            "listing": listing,
            "title": title,
            "description": description,
            "tags": tags,
            "image_url": image_url,
            "seo_title": seo_title,
            "seo_description": seo_description,
            "json_ld": json.dumps(json_ld_obj, ensure_ascii=False),
            "csp_nonce": nonce,
        },
        headers=_csp_headers(nonce, settings.app_base_url),
    )


@router.get("/sitemap.xml")
async def sitemap_xml(db: DbSession, settings: AppSettings) -> Response:
    """Generate dynamic XML sitemap for all published listings across languages."""
    base = settings.app_base_url.rstrip("/")
    rows = (
        await db.scalars(
            select(Listing)
            .where(Listing.status == "published", Listing.deleted_at.is_(None))
            .order_by(Listing.published_at.desc())
        )
    ).all()
    urls = [f"<url><loc>{base}/</loc><changefreq>daily</changefreq></url>"]
    for row in rows:
        lastmod = row.updated_at.strftime("%Y-%m-%d")
        urls.append(
            f"<url><loc>{base}/products/{row.slug}</loc>"
            f"<lastmod>{lastmod}</lastmod><changefreq>weekly</changefreq></url>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(urls) + "</urlset>"
    )
    return Response(content=xml, media_type="application/xml")


@router.get("/robots.txt")
async def robots_txt(settings: AppSettings) -> Response:
    """Serve robots.txt pointing crawlers to sitemap.xml."""
    base = settings.app_base_url.rstrip("/")
    content = (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /products/\n"
        "Disallow: /api/\n"
        f"Sitemap: {base}/sitemap.xml\n"
    )
    return Response(content=content, media_type="text/plain")


@router.get("/app/manifest.webmanifest")
async def spa_manifest() -> Response:
    """Serve PWA web manifest."""
    path = _FRONTEND_DIST / "manifest.webmanifest"
    if path.exists():
        return FileResponse(path, media_type="application/manifest+json")
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Manifest not built")


@router.get("/app/sw.js")
async def spa_sw() -> Response:
    """Serve PWA service worker."""
    path = _FRONTEND_DIST / "sw.js"
    if path.exists():
        return FileResponse(path, media_type="application/javascript")
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="SW not built")


@router.get("/app", response_class=Response)
@router.get("/app/{spa_path:path}", response_class=Response)
async def serve_spa_shell(spa_path: str = "") -> Response:
    """Serve Vite-built seller/buyer PWA shell with History-API fallback."""
    index_path = _FRONTEND_DIST / "index.html"
    if index_path.exists():
        return FileResponse(index_path, media_type="text/html")
    return HTMLResponse(
        content="<!doctype html><html><body><h1>KalaSaarthi Studio</h1></body></html>",
        status_code=200,
    )
