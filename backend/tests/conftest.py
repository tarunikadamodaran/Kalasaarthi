"""Shared pytest fixtures wired to real PostgreSQL and Redis test instances."""

import os
from collections.abc import AsyncIterator

import pytest
from app.core.config import Settings
from app.core.redis import create_redis_client
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
def test_settings() -> Settings:
    """Return test settings pointing to real Postgres and Redis."""
    return Settings(
        app_env="test",
        database_url=(
            os.getenv("TEST_DATABASE_URL")
            or os.getenv("DATABASE_URL")
            or "postgresql+asyncpg://kalasaarthi:kalasaarthi_dev_pass@localhost:5432/kalasaarthi"
        ),
        redis_url=os.getenv("TEST_REDIS_URL")
        or os.getenv("REDIS_URL")
        or "redis://localhost:6379/1",
        jwt_secret_key="test-jwt-secret-key-at-least-32-bytes-long",
        csrf_secret_key="test-csrf-secret-key-at-least-32-bytes-long",
        ai_provider="mock",
        auth_max_failed_attempts=3,
        auth_lockout_seconds=60,
        s3_endpoint_url=(
            os.getenv("TEST_S3_ENDPOINT") or os.getenv("S3_ENDPOINT_URL") or "http://localhost:9000"
        ),
        s3_public_endpoint_url=(
            os.getenv("TEST_S3_ENDPOINT")
            or os.getenv("S3_PUBLIC_ENDPOINT_URL")
            or "http://localhost:9000"
        ),
        s3_bucket_name="kalasaarthi-test",
        s3_access_key_id=(
            os.getenv("TEST_S3_ACCESS_KEY") or os.getenv("S3_ACCESS_KEY_ID") or "minioadmin"
        ),
        s3_secret_access_key=(
            os.getenv("TEST_S3_SECRET_KEY") or os.getenv("S3_SECRET_ACCESS_KEY") or "minioadmin123"
        ),
    )


@pytest.fixture
async def client(test_settings: Settings) -> AsyncIterator[AsyncClient]:
    """Yield an AsyncClient bound to the FastAPI app with lifespan active."""
    app = create_app(test_settings)
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
            yield async_client


@pytest.fixture
async def db_session(test_settings: Settings) -> AsyncIterator[AsyncSession]:
    """Yield an async database session against real PostgreSQL."""
    app = create_app(test_settings)
    async with app.router.lifespan_context(app), app.state.session_factory() as session:
        yield session
        await session.rollback()


@pytest.fixture(autouse=True)
async def _clean_state(test_settings: Settings) -> AsyncIterator[None]:
    """Clean PostgreSQL tables and test Redis DB after each test."""
    yield
    app = create_app(test_settings)
    async with app.router.lifespan_context(app), app.state.session_factory() as session:
        await session.execute(
            text(
                "TRUNCATE TABLE audit_log, ai_generations, payments, order_items, orders, "
                "listing_media, listings, categories, seller_profiles, refresh_tokens, users "
                "RESTART IDENTITY CASCADE"
            )
        )
        await session.commit()

    redis_client = create_redis_client(test_settings.redis_url)
    try:
        await redis_client.flushdb()
    finally:
        await redis_client.aclose()


async def ensure_extensions(session: AsyncSession) -> None:
    """Verify pg_trgm and unaccent are active."""
    result = await session.execute(
        text("SELECT extname FROM pg_extension WHERE extname IN ('pg_trgm', 'unaccent')")
    )
    names = {row[0] for row in result.all()}
    assert {"pg_trgm", "unaccent"}.issubset(names)
