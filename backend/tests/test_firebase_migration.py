"""End-to-end migration verification against PostgreSQL and scrypt->argon2id upgrade."""

import base64
import hashlib
import os
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.core.security import verify_password  # noqa: E402
from app.models import Listing, User  # noqa: E402
from scripts.migrate_firebase import migrate_dataset  # type: ignore[import-not-found]  # noqa: E402


def _make_scrypt_hash(password: str, signer_key_b64: str, salt_sep_b64: str, salt_b64: str) -> str:
    salt = base64.b64decode(salt_b64) + base64.b64decode(salt_sep_b64)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=1 << 14,
        r=8,
        p=1,
        dklen=32,
    )
    cipher = Cipher(algorithms.AES(derived[:32]), modes.CTR(b"\x00" * 16))
    enc = cipher.encryptor()
    out = enc.update(base64.b64decode(signer_key_b64)) + enc.finalize()
    return base64.b64encode(out).decode("ascii")


@pytest.mark.asyncio
async def test_migration_is_idempotent_and_preserves_scrypt_login(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    signer_b64 = base64.b64encode(os.urandom(32)).decode("ascii")
    sep_b64 = base64.b64encode(b"sep").decode("ascii")
    salt_b64 = base64.b64encode(b"user-salt-01").decode("ascii")
    pw_hash = _make_scrypt_hash("LegacyCraft#2025", signer_b64, sep_b64, salt_b64)

    app_settings = client._transport.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(app_settings, "firebase_scrypt_signer_key", signer_b64)
    monkeypatch.setattr(app_settings, "firebase_scrypt_salt_separator", sep_b64)
    monkeypatch.setattr(app_settings, "firebase_scrypt_rounds", 8)
    monkeypatch.setattr(app_settings, "firebase_scrypt_mem_cost", 14)

    auth_users = [
        {
            "localId": "uid-artisan-01",
            "phoneNumber": "+919800099111",
            "displayName": "Meenakshi Artisan",
            "preferredLanguage": "ta",
            "customClaims": {"role": "seller"},
        },
        {
            "localId": "uid-buyer-01",
            "email": "legacy.buyer@example.com",
            "displayName": "Karthik Buyer",
            "passwordHash": pw_hash,
            "salt": salt_b64,
            "customClaims": {"role": "buyer"},
        },
    ]
    firestore_data = {
        "sellers": [
            {
                "uid": "uid-artisan-01",
                "shopName": "Kanchipuram Looms",
                "craftTradition": "Silk Weaving",
                "district": "Kanchipuram",
                "state": "Tamil Nadu",
                "verified": True,
            }
        ],
        "categories": [
            {"slug": "handloom", "name_en": "Handloom", "name_hi": "हथकरघा", "name_ta": "கைத்தறி"}
        ],
        "listings": [
            {
                "sellerUid": "uid-artisan-01",
                "category": "handloom",
                "slug": "kanchipuram-migrated-saree",
                "sourceLanguage": "ta",
                "status": "published",
                "title_en": "Kanchipuram Pure Zari Saree",
                "title_ta": "காஞ்சிபுரம் ஜரிகை பட்டு புடவை",
                "description_en": "Migrated heirloom silk saree woven by hand.",
                "pricePaise": 450000,
                "stockQty": 3,
            }
        ],
    }

    first = await migrate_dataset(db_session, auth_users=auth_users, firestore_data=firestore_data)
    assert first.users_created == 2
    assert first.sellers_created == 1
    assert first.categories_created == 1
    assert first.listings_created == 1

    # Second run must be completely idempotent
    second = await migrate_dataset(db_session, auth_users=auth_users, firestore_data=firestore_data)
    assert second.users_created == 0
    assert second.users_skipped == 2
    assert second.listings_created == 0
    assert second.listings_skipped == 1

    listing = await db_session.scalar(
        select(Listing).where(Listing.slug == "kanchipuram-migrated-saree")
    )
    assert listing is not None
    assert listing.price_paise == 450000

    # Migrated buyer logs in cleanly with legacy password and upgrades hash to argon2id
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "legacy.buyer@example.com", "password": "LegacyCraft#2025"},
    )
    assert login_resp.status_code == 200
    upgraded_user = await db_session.scalar(
        select(User).where(User.email == "legacy.buyer@example.com")
    )
    assert upgraded_user is not None
    await db_session.refresh(upgraded_user)
    assert upgraded_user.legacy_password_hash is None
    assert upgraded_user.password_hash is not None
    assert upgraded_user.password_hash.startswith("$argon2id$")
    assert verify_password("LegacyCraft#2025", upgraded_user.password_hash)
