"""One-off idempotent Firebase -> PostgreSQL + S3/MinIO migration tool.

`firebase-admin` is isolated exclusively inside this script and is never
imported by runtime backend or frontend application code. Supports either
connecting directly to a Firebase project (`--service-account`) or migrating
from offline JSON exports (`--auth-export` + `--firestore-export`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.db import create_engine_and_sessionmaker, new_uuid7  # noqa: E402
from app.core.net import safe_fetch_bytes  # noqa: E402
from app.models import Category, Listing, ListingMedia, SellerProfile, User  # noqa: E402
from app.modules.listings.service import make_slug  # noqa: E402
from app.modules.media.processor import process_uploaded_image  # noqa: E402
from app.modules.media.storage import S3Storage  # noqa: E402
from sqlalchemy import select  # noqa: E402

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class MigrationSummary:
    """Counts recorded across a migration run."""

    users_created: int = 0
    users_skipped: int = 0
    sellers_created: int = 0
    categories_created: int = 0
    listings_created: int = 0
    listings_skipped: int = 0
    media_migrated: int = 0
    media_failed: int = 0


def load_live_firebase_exports(
    service_account_path: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read Firebase Auth users and Firestore collections via firebase-admin."""
    import firebase_admin  # type: ignore[import-not-found]
    from firebase_admin import auth as fb_auth  # type: ignore[import-not-found]
    from firebase_admin import credentials, firestore  # type: ignore[import-not-found]

    if not firebase_admin._apps:
        cred = credentials.Certificate(str(service_account_path))
        firebase_admin.initialize_app(cred)

    auth_records: list[dict[str, Any]] = []
    page = fb_auth.list_users()
    while page:
        for user in page.users:
            auth_records.append(
                {
                    "localId": user.uid,
                    "email": user.email,
                    "phoneNumber": user.phone_number,
                    "displayName": user.display_name or "Migrated User",
                    "disabled": bool(user.disabled),
                    "passwordHash": getattr(user, "password_hash", None),
                    "salt": getattr(user, "password_salt", None),
                    "customAttributes": json.dumps(user.custom_claims or {}),
                }
            )
        page = page.get_next_page()

    fs_client = firestore.client()
    firestore_data: dict[str, list[dict[str, Any]]] = {
        "categories": [],
        "sellers": [],
        "listings": [],
    }
    for col_name in ("categories", "sellers", "listings"):
        for doc in fs_client.collection(col_name).stream():
            payload = doc.to_dict() or {}
            payload["_id"] = doc.id
            firestore_data[col_name].append(payload)

    return auth_records, firestore_data


async def _find_existing_user(
    db: AsyncSession,
    *,
    firebase_uid: str | None,
    email: str | None,
    phone: str | None,
) -> User | None:
    if firebase_uid:
        by_uid = await db.scalar(select(User).where(User.firebase_uid == firebase_uid))
        if by_uid is not None:
            return by_uid
    if email:
        by_email = await db.scalar(
            select(User).where(User.email == email.lower(), User.deleted_at.is_(None))
        )
        if by_email is not None:
            return by_email
    if phone:
        by_phone = await db.scalar(
            select(User).where(User.phone == phone, User.deleted_at.is_(None))
        )
        if by_phone is not None:
            return by_phone
    return None


def _parse_role(record: dict[str, Any]) -> str:
    raw_claims = record.get("customAttributes") or record.get("customClaims") or {}
    if isinstance(raw_claims, str):
        try:
            raw_claims = json.loads(raw_claims)
        except json.JSONDecodeError:
            raw_claims = {}
    role = str(raw_claims.get("role", "")).lower()
    if role in {"seller", "buyer", "admin"}:
        return role
    if record.get("phoneNumber") and not record.get("email"):
        return "seller"
    return "buyer"


async def migrate_dataset(
    db: AsyncSession,
    *,
    auth_users: list[dict[str, Any]],
    firestore_data: dict[str, Any],
    storage: S3Storage | None = None,
) -> MigrationSummary:
    """Idempotently migrate exported Firebase Auth users, Firestore docs, and optional media."""
    summary = MigrationSummary()
    uid_map: dict[str, UUID] = {}

    for rec in auth_users:
        fb_uid = str(rec.get("localId") or rec.get("uid") or "").strip()
        email_raw = rec.get("email")
        email = str(email_raw).strip().lower() if email_raw else None
        phone_raw = rec.get("phoneNumber")
        phone = str(phone_raw).strip() if phone_raw else None
        if not fb_uid and not email and not phone:
            continue

        existing = await _find_existing_user(
            db, firebase_uid=fb_uid or None, email=email, phone=phone
        )
        if existing is not None:
            uid_map[fb_uid] = existing.id
            summary.users_skipped += 1
            continue

        lang = str(rec.get("preferredLanguage") or "en")
        if lang not in {"en", "hi", "ta"}:
            lang = "en"
        user = User(
            id=new_uuid7(),
            firebase_uid=fb_uid or None,
            role=_parse_role(rec),
            email=email,
            phone=phone,
            full_name=str(rec.get("displayName") or "Artisan User")[:120],
            preferred_language=lang,
            legacy_password_hash=rec.get("passwordHash"),
            legacy_password_salt=rec.get("salt"),
            is_active=not bool(rec.get("disabled", False)),
            consent_given_at=datetime.now(UTC),
        )
        db.add(user)
        await db.flush()
        uid_map[fb_uid] = user.id
        summary.users_created += 1

    # Seller profiles
    for prof in firestore_data.get("sellers", []):
        owner_uid = str(prof.get("uid") or prof.get("sellerId") or prof.get("_id") or "")
        user_id = uid_map.get(owner_uid)
        if user_id is None:
            continue
        existing_prof = await db.scalar(
            select(SellerProfile).where(SellerProfile.user_id == user_id)
        )
        if existing_prof is not None:
            continue
        db.add(
            SellerProfile(
                id=new_uuid7(),
                user_id=user_id,
                shop_name=str(prof.get("shopName") or prof.get("shop_name") or "Artisan Workshop")[
                    :150
                ],
                craft_tradition=prof.get("craftTradition"),
                bio=prof.get("bio"),
                district=prof.get("district"),
                state=prof.get("state"),
                pincode=prof.get("pincode"),
                is_verified=bool(prof.get("verified", False)),
            )
        )
        summary.sellers_created += 1

    # Categories
    cat_map: dict[str, UUID] = {}
    for cat in firestore_data.get("categories", []):
        slug = str(cat.get("slug") or cat.get("_id") or "").strip().lower()
        if not slug:
            continue
        existing_cat = await db.scalar(select(Category).where(Category.slug == slug))
        if existing_cat is not None:
            cat_map[slug] = existing_cat.id
            continue
        row = Category(
            id=new_uuid7(),
            slug=slug,
            name_en=str(cat.get("name_en") or slug.title())[:100],
            name_hi=str(cat.get("name_hi") or slug.title())[:100],
            name_ta=str(cat.get("name_ta") or slug.title())[:100],
        )
        db.add(row)
        await db.flush()
        cat_map[slug] = row.id
        summary.categories_created += 1

    # Listings & SSRF-safe media download -> S3/MinIO
    for item in firestore_data.get("listings", []):
        seller_uid = str(item.get("sellerUid") or item.get("seller_id") or "")
        seller_id = uid_map.get(seller_uid)
        if seller_id is None:
            continue
        slug_raw = str(item.get("slug") or "").strip().lower()
        title_en = str(item.get("title_en") or item.get("title") or "Handcrafted Item")[:200]
        slug = slug_raw or make_slug(title_en)

        existing_listing = await db.scalar(select(Listing).where(Listing.slug == slug))
        if existing_listing is not None:
            summary.listings_skipped += 1
            continue

        src_lang = str(item.get("sourceLanguage") or "en")
        if src_lang not in {"en", "hi", "ta"}:
            src_lang = "en"
        raw_status = str(item.get("status") or "published")
        status_val = raw_status if raw_status in {"draft", "published", "archived"} else "draft"

        listing = Listing(
            id=new_uuid7(),
            seller_id=seller_id,
            category_id=cat_map.get(str(item.get("category") or "").lower()),
            slug=slug,
            status=status_val,
            source_language=src_lang,
            title_en=title_en,
            title_hi=str(item.get("title_hi") or title_en)[:200],
            title_ta=str(item.get("title_ta") or title_en)[:200],
            description_en=str(item.get("description_en") or item.get("description") or ""),
            description_hi=str(item.get("description_hi") or item.get("description") or ""),
            description_ta=str(item.get("description_ta") or item.get("description") or ""),
            tags_en=list(item.get("tags_en") or []),
            tags_hi=list(item.get("tags_hi") or []),
            tags_ta=list(item.get("tags_ta") or []),
            seo_meta=dict(item.get("seo_meta") or {}),
            price_paise=max(0, int(item.get("pricePaise") or item.get("price_paise") or 0)),
            stock_qty=max(0, int(item.get("stockQty") or item.get("stock_qty") or 1)),
            published_at=datetime.now(UTC) if status_val == "published" else None,
        )
        db.add(listing)
        await db.flush()
        summary.listings_created += 1

        image_url = item.get("imageUrl")
        if storage is not None and isinstance(image_url, str) and image_url.startswith("http"):
            try:
                raw_bytes, _ctype = await safe_fetch_bytes(image_url)
                processed = process_uploaded_image(raw_bytes)
                media_id = new_uuid7()
                base_key = f"migrated/{seller_id}/{media_id}.webp"
                await storage.put_object_bytes(
                    base_key, processed.sanitized_bytes, processed.sanitized_mime
                )
                variant_keys: dict[str, str] = {}
                for suffix, (v_bytes, v_mime) in processed.variants.items():
                    v_key = f"migrated/{seller_id}/{media_id}_{suffix}"
                    await storage.put_object_bytes(v_key, v_bytes, v_mime)
                    variant_keys[suffix] = v_key
                db.add(
                    ListingMedia(
                        id=media_id,
                        listing_id=listing.id,
                        uploader_id=seller_id,
                        media_type="image",
                        object_key=base_key,
                        mime_type=processed.sanitized_mime,
                        byte_size=len(processed.sanitized_bytes),
                        width=processed.width,
                        height=processed.height,
                        blurhash=processed.blurhash_str,
                        variants=variant_keys,
                        status="ready",
                        sort_order=0,
                    )
                )
                summary.media_migrated += 1
            except Exception:
                summary.media_failed += 1

    await db.commit()
    return summary


async def _run_cli(args: argparse.Namespace) -> None:
    settings = get_settings()
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    storage = S3Storage(settings)
    await storage.ensure_bucket()

    if args.service_account:
        auth_users, fs_data = load_live_firebase_exports(Path(args.service_account))
    else:
        auth_payload = json.loads(Path(args.auth_export).read_text(encoding="utf-8"))
        auth_users = (
            auth_payload.get("users", auth_payload)
            if isinstance(auth_payload, dict)
            else auth_payload
        )
        fs_data = json.loads(Path(args.firestore_export).read_text(encoding="utf-8"))

    try:
        async with session_factory() as db:
            summary = await migrate_dataset(
                db,
                auth_users=auth_users,
                firestore_data=fs_data,
                storage=None if args.skip_media else storage,
            )
            print(json.dumps(asdict(summary), indent=2))
    finally:
        await engine.dispose()


def main() -> None:
    """CLI entrypoint for one-off Firebase migration."""
    parser = argparse.ArgumentParser(
        description="Migrate Firebase data to KalaSaarthi PostgreSQL/S3"
    )
    parser.add_argument("--service-account", help="Path to Firebase service account JSON")
    parser.add_argument("--auth-export", help="Path to offline Firebase Auth export JSON")
    parser.add_argument("--firestore-export", help="Path to offline Firestore export JSON")
    parser.add_argument("--skip-media", action="store_true", help="Skip remote image fetch/upload")
    args = parser.parse_args()
    if not args.service_account and not (args.auth_export and args.firestore_export):
        parser.error("Provide --service-account or both --auth-export and --firestore-export")
    asyncio.run(_run_cli(args))


if __name__ == "__main__":
    main()
