"""Redis-backed rate limiting and progressive account lockout helpers."""

from fastapi import HTTPException, status
from redis.asyncio import Redis


async def enforce_rate_limit(
    redis: Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Enforce fixed-window counter rate limit in Redis."""
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, window_seconds)
    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait before trying again.",
        )


async def ensure_not_locked(redis: Redis, *, lockout_key: str) -> None:
    """Raise 423 Locked if account/phone is temporarily locked out."""
    ttl = await redis.ttl(lockout_key)
    if ttl and ttl > 0:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked due to repeated failed attempts.",
        )


async def record_failed_attempt(
    redis: Redis,
    *,
    attempt_key: str,
    lockout_key: str,
    max_attempts: int,
    lockout_seconds: int,
) -> None:
    """Increment failure counter and lock account once threshold is reached."""
    attempts = await redis.incr(attempt_key)
    if attempts == 1:
        await redis.expire(attempt_key, lockout_seconds)
    if attempts >= max_attempts:
        await redis.set(lockout_key, "1", ex=lockout_seconds)
        await redis.delete(attempt_key)


async def clear_failed_attempts(redis: Redis, *, attempt_key: str, lockout_key: str) -> None:
    """Reset failure counter upon successful authentication."""
    await redis.delete(attempt_key, lockout_key)
