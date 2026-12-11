"""ARQ worker configuration and lifecycle hooks."""

from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger

logger = get_logger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize worker context."""
    settings = get_settings()
    configure_logging(settings.log_level)
    ctx["settings"] = settings
    logger.info("arq_worker_started", env=settings.app_env)


async def shutdown(ctx: dict[str, Any]) -> None:
    """Clean up worker context."""
    logger.info("arq_worker_stopped")


async def ping_task(ctx: dict[str, Any]) -> str:
    """Baseline worker health task."""
    return "pong"


class WorkerSettings:
    """ARQ worker settings bound to Redis URL from environment."""

    functions: ClassVar[list[Any]] = [ping_task]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 180
