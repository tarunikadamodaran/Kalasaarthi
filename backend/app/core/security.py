"""Cryptographic primitives: argon2id, Firebase scrypt legacy verifier, JWT, refresh, CSRF."""

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import Response

from app.core.config import Settings

_ARGON2 = PasswordHasher()

ACCESS_COOKIE_NAME = "ks_access"
REFRESH_COOKIE_NAME = "ks_refresh"
CSRF_COOKIE_NAME = "ks_csrf"


def hash_password(password: str) -> str:
    """Hash a plaintext password with argon2id."""
    return _ARGON2.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an argon2id hash."""
    try:
        return _ARGON2.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_firebase_scrypt(
    *,
    password: str,
    password_hash_b64: str,
    salt_b64: str,
    signer_key_b64: str,
    salt_separator_b64: str = "",
    rounds: int = 8,
    mem_cost: int = 14,
) -> bool:
    """Verify a Firebase Auth modified-scrypt password hash.

    Firebase Auth derives a 32-byte key via scrypt(password, salt + salt_separator,
    N=2**mem_cost, r=rounds, p=1) and AES-256-CTR encrypts the project's signer_key
    with a zero nonce.
    """
    if not (password_hash_b64 and salt_b64 and signer_key_b64):
        return False
    try:
        salt = base64.b64decode(salt_b64) + base64.b64decode(salt_separator_b64)
        signer_key = base64.b64decode(signer_key_b64)
        expected = base64.b64decode(password_hash_b64)
    except Exception:
        return False

    n_param = 1 << mem_cost
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n_param,
        r=rounds,
        p=1,
        maxmem=max(64 * 1024 * 1024, 128 * n_param * rounds * 2),
        dklen=32,
    )
    cipher = Cipher(algorithms.AES(derived), modes.CTR(b"\x00" * 16))
    encryptor = cipher.encryptor()
    actual = encryptor.update(signer_key) + encryptor.finalize()
    return hmac.compare_digest(actual, expected)


def create_access_token(*, user_id: UUID, role: str, settings: Settings) -> str:
    """Create a short-lived signed JWT access token."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "role", "exp", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return dict(payload)


def generate_opaque_token() -> str:
    """Generate a high-entropy URL-safe opaque token."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of an opaque token or OTP."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_csrf_token(settings: Settings) -> str:
    """Create an HMAC-signed stateless CSRF double-submit token."""
    nonce = secrets.token_urlsafe(24)
    sig = hmac.new(
        settings.csrf_secret_key.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{sig}"


def verify_csrf_token(
    cookie_token: str | None, header_token: str | None, settings: Settings
) -> bool:
    """Verify double-submit CSRF cookie matches header and carries a valid HMAC."""
    if not cookie_token or not header_token:
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False
    if "." not in cookie_token:
        return False
    nonce, sig = cookie_token.split(".", 1)
    expected_sig = hmac.new(
        settings.csrf_secret_key.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected_sig)


def set_auth_cookies(
    *,
    response: Response,
    access_token: str,
    refresh_token: str,
    csrf_token: str,
    settings: Settings,
) -> None:
    """Attach httpOnly access/refresh cookies and readable CSRF cookie."""
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/api/v1/auth",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    """Expire authentication and CSRF cookies."""
    response.delete_cookie(key=ACCESS_COOKIE_NAME, path="/", secure=settings.cookie_secure)
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME, path="/api/v1/auth", secure=settings.cookie_secure
    )
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", secure=settings.cookie_secure)
