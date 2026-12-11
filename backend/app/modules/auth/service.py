"""Authentication business logic (register, login, OTP, refresh rotation, audit)."""

import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from redis.asyncio import Redis
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.security import (
    create_access_token,
    generate_csrf_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_firebase_scrypt,
    verify_password,
)
from app.models import AuditLog, RefreshToken, User
from app.modules.auth.rate_limit import (
    clear_failed_attempts,
    enforce_rate_limit,
    ensure_not_locked,
    record_failed_attempt,
)
from app.modules.notifications.sms import SMSProvider


async def write_audit_log(
    db: AsyncSession,
    *,
    actor_id: UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit log entry."""
    db.add(
        AuditLog(
            id=new_uuid7(),
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:256] or None,
            metadata_json=metadata or {},
        )
    )


async def issue_session_tokens(
    db: AsyncSession,
    *,
    user: User,
    settings: Settings,
    family_id: UUID | None = None,
) -> tuple[str, str, str]:
    """Create JWT access token, persisted rotating refresh token, and CSRF token."""
    access_token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    raw_refresh = generate_opaque_token()
    csrf_token = generate_csrf_token(settings)
    resolved_family = family_id or new_uuid7()

    refresh_row = RefreshToken(
        id=new_uuid7(),
        user_id=user.id,
        token_hash=hash_token(raw_refresh),
        family_id=resolved_family,
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_row)
    return access_token, raw_refresh, csrf_token


async def register_buyer(
    db: AsyncSession,
    redis: Redis,
    *,
    email: str,
    password: str,
    full_name: str,
    preferred_language: str,
    accepted_terms: bool,
    ip_address: str,
    user_agent: str | None,
    settings: Settings,
) -> tuple[User, str, str, str]:
    """Register a buyer account with argon2id password hashing."""
    await enforce_rate_limit(
        redis, key=f"rl:register:ip:{ip_address}", limit=10, window_seconds=300
    )
    normalized_email = email.lower().strip()
    existing = await db.scalar(
        select(User).where(User.email == normalized_email, User.deleted_at.is_(None))
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        id=new_uuid7(),
        role="buyer",
        email=normalized_email,
        full_name=full_name.strip(),
        preferred_language=preferred_language,
        password_hash=hash_password(password),
        consent_given_at=datetime.now(UTC) if accepted_terms else None,
    )
    db.add(user)
    await db.flush()

    access_token, raw_refresh, csrf_token = await issue_session_tokens(
        db, user=user, settings=settings
    )
    await write_audit_log(
        db,
        actor_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    await db.refresh(user)
    return user, access_token, raw_refresh, csrf_token


async def login_with_email(
    db: AsyncSession,
    redis: Redis,
    *,
    email: str,
    password: str,
    ip_address: str,
    user_agent: str | None,
    settings: Settings,
) -> tuple[User, str, str, str]:
    """Authenticate buyer/admin via email+password, upgrading Firebase scrypt hashes."""
    normalized_email = email.lower().strip()
    await enforce_rate_limit(redis, key=f"rl:login:ip:{ip_address}", limit=20, window_seconds=60)
    await enforce_rate_limit(
        redis, key=f"rl:login:acct:{normalized_email}", limit=15, window_seconds=300
    )

    attempt_key = f"fail:login:{normalized_email}"
    lockout_key = f"lock:login:{normalized_email}"
    await ensure_not_locked(redis, lockout_key=lockout_key)

    user = await db.scalar(
        select(User).where(
            User.email == normalized_email,
            User.deleted_at.is_(None),
            User.is_active.is_(True),
        )
    )

    authenticated = False
    upgraded_from_scrypt = False
    if user is not None:
        if user.password_hash and verify_password(password, user.password_hash):
            authenticated = True
        elif (
            user.legacy_password_hash
            and user.legacy_password_salt
            and verify_firebase_scrypt(
                password=password,
                password_hash_b64=user.legacy_password_hash,
                salt_b64=user.legacy_password_salt,
                signer_key_b64=settings.firebase_scrypt_signer_key,
                salt_separator_b64=settings.firebase_scrypt_salt_separator,
                rounds=settings.firebase_scrypt_rounds,
                mem_cost=settings.firebase_scrypt_mem_cost,
            )
        ):
            authenticated = True
            upgraded_from_scrypt = True
            user.password_hash = hash_password(password)
            user.legacy_password_hash = None
            user.legacy_password_salt = None

    if not authenticated or user is None:
        await record_failed_attempt(
            redis,
            attempt_key=attempt_key,
            lockout_key=lockout_key,
            max_attempts=settings.auth_max_failed_attempts,
            lockout_seconds=settings.auth_lockout_seconds,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    await clear_failed_attempts(redis, attempt_key=attempt_key, lockout_key=lockout_key)
    access_token, raw_refresh, csrf_token = await issue_session_tokens(
        db, user=user, settings=settings
    )
    await write_audit_log(
        db,
        actor_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
        metadata={"upgraded_from_scrypt": upgraded_from_scrypt},
    )
    await db.commit()
    await db.refresh(user)
    return user, access_token, raw_refresh, csrf_token


async def request_phone_otp(
    redis: Redis,
    sms_provider: SMSProvider,
    *,
    phone: str,
    preferred_language: str,
    ip_address: str,
    settings: Settings,
) -> int:
    """Generate and dispatch a 6-digit OTP for artisan phone login."""
    await enforce_rate_limit(redis, key=f"rl:otp:ip:{ip_address}", limit=10, window_seconds=300)
    await enforce_rate_limit(redis, key=f"rl:otp:phone:{phone}", limit=5, window_seconds=300)
    await ensure_not_locked(redis, lockout_key=f"lock:otp:{phone}")

    code = f"{secrets.randbelow(1_000_000):06d}"
    await redis.set(f"otp:code:{phone}", hash_token(code), ex=settings.otp_ttl_seconds)
    await sms_provider.send_otp(phone, code, language=preferred_language)
    return settings.otp_ttl_seconds


async def verify_phone_otp(
    db: AsyncSession,
    redis: Redis,
    *,
    phone: str,
    code: str,
    full_name: str | None,
    preferred_language: str,
    accepted_terms: bool,
    ip_address: str,
    user_agent: str | None,
    settings: Settings,
) -> tuple[User, str, str, str]:
    """Verify artisan phone OTP, auto-creating a seller account on first login."""
    await enforce_rate_limit(
        redis, key=f"rl:otp_verify:ip:{ip_address}", limit=20, window_seconds=60
    )
    attempt_key = f"fail:otp:{phone}"
    lockout_key = f"lock:otp:{phone}"
    await ensure_not_locked(redis, lockout_key=lockout_key)

    stored_hash = await redis.get(f"otp:code:{phone}")
    if not stored_hash or not hmac.compare_digest(stored_hash, hash_token(code)):
        await record_failed_attempt(
            redis,
            attempt_key=attempt_key,
            lockout_key=lockout_key,
            max_attempts=settings.auth_max_failed_attempts,
            lockout_seconds=settings.auth_lockout_seconds,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired OTP",
        )

    await redis.delete(f"otp:code:{phone}")
    await clear_failed_attempts(redis, attempt_key=attempt_key, lockout_key=lockout_key)

    user = await db.scalar(select(User).where(User.phone == phone, User.deleted_at.is_(None)))
    if user is None:
        user = User(
            id=new_uuid7(),
            role="seller",
            phone=phone,
            full_name=(full_name or f"Artisan {phone[-4:]}").strip(),
            preferred_language=preferred_language,
            consent_given_at=datetime.now(UTC) if accepted_terms else None,
        )
        db.add(user)
        await db.flush()
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    access_token, raw_refresh, csrf_token = await issue_session_tokens(
        db, user=user, settings=settings
    )
    await write_audit_log(
        db,
        actor_id=user.id,
        action="auth.otp_login",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    await db.refresh(user)
    return user, access_token, raw_refresh, csrf_token


async def rotate_refresh_session(
    db: AsyncSession,
    *,
    raw_refresh_token: str,
    ip_address: str,
    user_agent: str | None,
    settings: Settings,
) -> tuple[User, str, str, str]:
    """Rotate refresh token and detect token reuse across the family."""
    token_hash = hash_token(raw_refresh_token)
    token_row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if token_row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    now = datetime.now(UTC)
    if token_row.revoked_at is not None:
        # Reuse detected: revoke every token in this family immediately.
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token_row.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await write_audit_log(
            db,
            actor_id=token_row.user_id,
            action="auth.refresh_reuse_detected",
            resource_type="refresh_token",
            resource_id=str(token_row.family_id),
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected; session revoked",
        )

    if token_row.expires_at <= now:
        token_row.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired",
        )

    user = await db.scalar(
        select(User).where(
            User.id == token_row.user_id, User.deleted_at.is_(None), User.is_active.is_(True)
        )
    )
    if user is None:
        token_row.revoked_at = now
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or inactive",
        )

    access_token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    new_raw_refresh = generate_opaque_token()
    csrf_token = generate_csrf_token(settings)
    new_row = RefreshToken(
        id=new_uuid7(),
        user_id=user.id,
        token_hash=hash_token(new_raw_refresh),
        family_id=token_row.family_id,
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(new_row)
    await db.flush()
    token_row.revoked_at = now
    token_row.replaced_by_id = new_row.id

    await db.commit()
    return user, access_token, new_raw_refresh, csrf_token


async def revoke_refresh_session(
    db: AsyncSession,
    *,
    raw_refresh_token: str | None,
) -> None:
    """Revoke the refresh token family on explicit logout."""
    if not raw_refresh_token:
        return
    token_hash = hash_token(raw_refresh_token)
    token_row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    if token_row is None:
        return
    now = datetime.now(UTC)
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token_row.family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()
