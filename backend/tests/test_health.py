"""Tests for health, readiness, and Prometheus metrics endpoints."""

import pytest
from app.core.config import Settings
from app.main import create_app
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_healthz_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/healthz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"]["process"] == "ok"
    assert "X-Request-ID" in response.headers


@pytest.mark.asyncio
async def test_readyz_checks_postgres_and_redis(client: AsyncClient) -> None:
    response = await client.get("/readyz")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["checks"] == {"postgres": "ok", "redis": "ok"}


@pytest.mark.asyncio
async def test_readyz_returns_503_when_dependencies_unreachable() -> None:
    bad_settings = Settings(
        app_env="test",
        database_url="postgresql+asyncpg://bad:bad@127.0.0.1:59999/bad",
        redis_url="redis://127.0.0.1:59998/0",
    )
    app = create_app(bad_settings)
    async with app.router.lifespan_context(app):
        from httpx import ASGITransport

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/readyz")
            assert response.status_code == 503
            payload = response.json()
            assert payload["status"] == "degraded"
            assert payload["checks"]["postgres"] == "error"
            assert payload["checks"]["redis"] == "error"


@pytest.mark.asyncio
async def test_metrics_exposes_prometheus_counters(client: AsyncClient) -> None:
    await client.get("/healthz")
    response = await client.get("/metrics")
    assert response.status_code == 200
    assert "kalasaarthi_http_requests_total" in response.text
