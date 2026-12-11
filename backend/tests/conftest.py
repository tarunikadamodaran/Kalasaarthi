"""Shared pytest fixtures wired to real PostgreSQL and Redis test instances."""

import os
from collections.abc import AsyncIterator

import pytest
from app.core.config import Settings
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
def test_settings() -> Settings:
    """Return test settings pointing to real Postgres and Redis."""
    return Settings(
        app_env="test",
        database_url=os.getenv(
            "TEST_DATABASE_URL",
            "postgresql+asyncpg://kalasaarthi:kalasaarthi_dev_pass@localhost:5432/kalasaarthi",
        ),
        redis_url=os.getenv("TEST_REDIS_URL", "redis://localhost:6379/1"),
        ai_provider="mock",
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
    """Yield a clean database session against real PostgreSQL."""
    app = create_app(test_settings)
    async with app.router.lifespan_context(app), app.state.session_factory() as session:
        yield session
        await session.rollback()


@pytest.fixture(autouse=True)
async def _clean_redis(test_settings: Settings) -> AsyncIterator[None]:
    """Flush test Redis DB after each test."""
    yield
    from app.core.redis import create_redis_client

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
