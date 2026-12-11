"""Authentication, OTP, refresh rotation, reuse detection, and Firebase scrypt tests."""

import base64
import hashlib
import os

import pytest
from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.redis import create_redis_client
from app.core.security import hash_token
from app.models import AuditLog, User
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _make_firebase_scrypt_hash(
    password: str,
    salt_b64: str,
    signer_key_b64: str,
    salt_separator_b64: str,
    rounds: int = 8,
    mem_cost: int = 14,
) -> str:
    salt = base64.b64decode(salt_b64) + base64.b64decode(salt_separator_b64)
    signer_key = base64.b64decode(signer_key_b64)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=1 << mem_cost,
        r=rounds,
        p=1,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )
    encryptor = Cipher(algorithms.AES(derived), modes.CTR(b"\x00" * 16)).encryptor()
    ciphertext = encryptor.update(signer_key) + encryptor.finalize()
    return base64.b64encode(ciphertext).decode("ascii")


@pytest.mark.asyncio
async def test_buyer_register_login_and_duplicate_conflict(client: AsyncClient) -> None:
    csrf_resp = await client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    assert "csrf_token" in csrf_resp.json()

    reg_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "Buyer@Example.com",
            "password": "StrongPassword123!",
            "full_name": "Ananya Sharma",
            "preferred_language": "hi",
            "accepted_terms": True,
        },
    )
    assert reg_resp.status_code == 201
    body = reg_resp.json()
    assert body["user"]["email"] == "buyer@example.com"
    assert body["user"]["role"] == "buyer"
    assert body["user"]["consent_given_at"] is not None

    dup_resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "buyer@example.com",
            "password": "StrongPassword123!",
            "full_name": "Ananya Sharma",
        },
    )
    assert dup_resp.status_code == 409

    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "buyer@example.com", "password": "StrongPassword123!"},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["email"] == "buyer@example.com"


@pytest.mark.asyncio
async def test_login_lockout_after_failed_attempts(client: AsyncClient) -> None:
    await client.post(
        "/api/v1/auth/register",
        json={
            "email": "locktest@example.com",
            "password": "CorrectPassword123!",
            "full_name": "Lock Test",
        },
    )
    for _ in range(3):
        bad = await client.post(
            "/api/v1/auth/login",
            json={"email": "locktest@example.com", "password": "wrong"},
        )
        assert bad.status_code == 401

    locked = await client.post(
        "/api/v1/auth/login",
        json={"email": "locktest@example.com", "password": "CorrectPassword123!"},
    )
    assert locked.status_code == 423


@pytest.mark.asyncio
async def test_firebase_scrypt_verified_and_upgraded_to_argon2id(
    test_settings: Settings,
    db_session: AsyncSession,
) -> None:
    signer_key_b64 = base64.b64encode(os.urandom(32)).decode("ascii")
    salt_b64 = base64.b64encode(b"firebase-salt-123").decode("ascii")
    sep_b64 = base64.b64encode(b"sep").decode("ascii")
    legacy_hash = _make_firebase_scrypt_hash(
        "LegacyPass#2025",
        salt_b64,
        signer_key_b64,
        sep_b64,
        rounds=8,
        mem_cost=10,
    )

    test_settings.firebase_scrypt_signer_key = signer_key_b64
    test_settings.firebase_scrypt_salt_separator = sep_b64
    test_settings.firebase_scrypt_rounds = 8
    test_settings.firebase_scrypt_mem_cost = 10

    user = User(
        id=new_uuid7(),
        role="buyer",
        email="migrated@example.com",
        full_name="Migrated User",
        preferred_language="en",
        password_hash=None,
        legacy_password_hash=legacy_hash,
        legacy_password_salt=salt_b64,
        firebase_uid="fb_uid_123",
    )
    db_session.add(user)
    await db_session.commit()

    from app.main import create_app
    from httpx import ASGITransport

    app = create_app(test_settings)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        resp = await c.post(
            "/api/v1/auth/login",
            json={"email": "migrated@example.com", "password": "LegacyPass#2025"},
        )
        assert resp.status_code == 200

    db_session.expire_all()
    refreshed_user = await db_session.scalar(
        select(User).where(User.email == "migrated@example.com")
    )
    assert refreshed_user is not None
    assert refreshed_user.password_hash is not None
    assert refreshed_user.password_hash.startswith("$argon2id$")
    assert refreshed_user.legacy_password_hash is None
    assert refreshed_user.legacy_password_salt is None


@pytest.mark.asyncio
async def test_artisan_otp_login_and_invalid_otp(
    client: AsyncClient, test_settings: Settings
) -> None:
    req_resp = await client.post(
        "/api/v1/auth/otp/request",
        json={"phone": "9876543210", "preferred_language": "ta"},
    )
    assert req_resp.status_code == 200
    assert req_resp.json()["sent"] is True

    # Set a deterministic OTP hash in test Redis to verify constant-time check
    redis = create_redis_client(test_settings.redis_url)
    try:
        await redis.set("otp:code:+919876543210", hash_token("482910"), ex=300)
    finally:
        await redis.aclose()

    bad_verify = await client.post(
        "/api/v1/auth/otp/verify",
        json={"phone": "+919876543210", "code": "000000"},
    )
    assert bad_verify.status_code == 401

    ok_verify = await client.post(
        "/api/v1/auth/otp/verify",
        json={
            "phone": "9876543210",
            "code": "482910",
            "full_name": "Kaveri Devi",
            "preferred_language": "ta",
        },
    )
    assert ok_verify.status_code == 200
    data = ok_verify.json()
    assert data["user"]["role"] == "seller"
    assert data["user"]["phone"] == "+919876543210"
    assert data["user"]["preferred_language"] == "ta"


@pytest.mark.asyncio
async def test_refresh_rotation_csrf_and_reuse_detection(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "rotate@example.com",
            "password": "StrongPassword123!",
            "full_name": "Rotate User",
        },
    )
    assert reg.status_code == 201
    csrf_token = reg.json()["csrf_token"]
    old_refresh_cookie = client.cookies.get("ks_refresh")
    assert old_refresh_cookie is not None

    # Refresh without CSRF header must fail 403
    no_csrf = await client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403

    # Valid refresh rotates token
    rotated = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert rotated.status_code == 200
    new_csrf = rotated.json()["csrf_token"]
    new_refresh_cookie = client.cookies.get("ks_refresh")
    assert new_refresh_cookie is not None
    assert new_refresh_cookie != old_refresh_cookie

    # Replay the old (revoked) refresh token -> triggers family-wide revocation
    client.cookies.set("ks_refresh", old_refresh_cookie)
    replayed = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": new_csrf},
    )
    assert replayed.status_code == 401
    assert "reuse detected" in replayed.json()["detail"].lower()

    # Even the previously valid new refresh token must now be revoked
    client.cookies.set("ks_refresh", new_refresh_cookie)
    client.cookies.set("ks_csrf", new_csrf)
    after_reuse = await client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": new_csrf},
    )
    assert after_reuse.status_code == 401

    reuse_audit = await db_session.scalar(
        select(AuditLog).where(AuditLog.action == "auth.refresh_reuse_detected")
    )
    assert reuse_audit is not None


@pytest.mark.asyncio
async def test_logout_revokes_session(client: AsyncClient) -> None:
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "logout@example.com",
            "password": "StrongPassword123!",
            "full_name": "Logout User",
        },
    )
    csrf_token = reg.json()["csrf_token"]
    logout_resp = await client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert logout_resp.status_code == 204
    me_resp = await client.get("/api/v1/auth/me")
    assert me_resp.status_code == 401
