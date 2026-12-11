"""ARQ worker configuration, lifecycle hooks, and background jobs."""

from datetime import UTC, datetime
from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import create_engine_and_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.models import ListingMedia
from app.modules.media.storage import S3Storage

logger = get_logger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize worker database, storage, and configuration context."""
    settings = get_settings()
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    ctx["settings"] = settings
    ctx["engine"] = engine
    ctx["session_factory"] = session_factory
    ctx["storage"] = S3Storage(settings)
    logger.info("arq_worker_started", env=settings.app_env)


async def shutdown(ctx: dict[str, Any]) -> None:
    """Clean up worker resources."""
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()
    logger.info("arq_worker_stopped")


async def ping_task(ctx: dict[str, Any]) -> str:
    """Baseline worker health task."""
    return "pong"


async def cleanup_expired_voice_clips(ctx: dict[str, Any]) -> int:
    """Purge expired voice clips per retention policy."""
    now = datetime.now(UTC)
    session_factory = ctx["session_factory"]
    storage: S3Storage = ctx["storage"]
    purged = 0
    async with session_factory() as session:
        expired = (
            await session.scalars(
                select(ListingMedia).where(
                    ListingMedia.media_type == "voice",
                    ListingMedia.expires_at <= now,
                    ListingMedia.deleted_at.is_(None),
                )
            )
        ).all()
        for clip in expired:
            await storage.delete_object(clip.object_key)
            clip.deleted_at = now
            purged += 1
        await session.commit()
    logger.info("voice_clips_purged", count=purged)
    return purged


class WorkerSettings:
    """ARQ worker settings bound to Redis URL from environment."""

    functions: ClassVar[list[Any]] = [ping_task, cleanup_expired_voice_clips]
    cron_jobs: ClassVar[list[Any]] = [
        cron(cleanup_expired_voice_clips, hour=3, minute=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 180
