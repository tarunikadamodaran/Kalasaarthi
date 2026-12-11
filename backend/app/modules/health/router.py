"""Liveness, readiness, and Prometheus metrics routes."""

from typing import Any, cast

from fastapi import APIRouter, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Gauge, generate_latest
from pydantic import BaseModel
from sqlalchemy import text

from app.core.logging import get_logger

router = APIRouter(tags=["health"])
logger = get_logger(__name__)

ARQ_QUEUE_DEPTH = Gauge(
    "kalasaarthi_arq_queue_depth",
    "Number of queued jobs waiting in the ARQ Redis queue",
)


class HealthStatus(BaseModel):
    """Health check response schema."""

    status: str
    checks: dict[str, str]


@router.get("/healthz", response_model=HealthStatus)
async def healthz() -> HealthStatus:
    """Liveness probe verifying process responsiveness."""
    return HealthStatus(status="ok", checks={"process": "ok"})


@router.get("/readyz", response_model=HealthStatus)
async def readyz(request: Request, response: Response) -> HealthStatus:
    """Readiness probe verifying PostgreSQL and Redis connectivity."""
    checks: dict[str, str] = {}
    healthy = True

    try:
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:
        logger.warning("readiness_postgres_failed", error=str(exc))
        checks["postgres"] = "error"
        healthy = False

    try:
        pong = await request.app.state.redis.ping()
        checks["redis"] = "ok" if pong else "error"
        if not pong:
            healthy = False
    except Exception as exc:
        logger.warning("readiness_redis_failed", error=str(exc))
        checks["redis"] = "error"
        healthy = False

    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return HealthStatus(status="degraded", checks=checks)

    return HealthStatus(status="ok", checks=checks)


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    """Prometheus scrape endpoint including live ARQ queue depth."""
    try:
        depth = int(await cast("Any", request.app.state.redis.zcard("arq:queue")))
        ARQ_QUEUE_DEPTH.set(depth)
    except Exception:
        ARQ_QUEUE_DEPTH.set(0)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)
