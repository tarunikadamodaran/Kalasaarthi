"""ARQ worker configuration, lifecycle hooks, and background jobs."""

from datetime import UTC, datetime
from typing import Any, ClassVar
from uuid import UUID

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import create_engine_and_sessionmaker
from app.core.logging import configure_logging, get_logger
from app.core.redis import create_redis_client
from app.models import ListingMedia
from app.modules.ai.service import run_ai_generation_pipeline
from app.modules.media.storage import S3Storage

logger = get_logger(__name__)


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize worker database, Redis, storage, and configuration context."""
    settings = get_settings()
    configure_logging(settings.log_level)
    engine, session_factory = create_engine_and_sessionmaker(settings.database_url)
    ctx["settings"] = settings
    ctx["engine"] = engine
    ctx["session_factory"] = session_factory
    ctx["redis"] = create_redis_client(settings.redis_url)
    ctx["storage"] = S3Storage(settings)
    logger.info("arq_worker_started", env=settings.app_env)


async def shutdown(ctx: dict[str, Any]) -> None:
    """Clean up worker resources."""
    redis_client = ctx.get("redis")
    if redis_client is not None:
        await redis_client.aclose()
    engine = ctx.get("engine")
    if engine is not None:
        await engine.dispose()
    logger.info("arq_worker_stopped")


async def ping_task(ctx: dict[str, Any]) -> str:
    """Baseline worker health task."""
    return "pong"


async def process_ai_listing_job(
    ctx: dict[str, Any],
    job_id: str,
    image_media_id: str,
    voice_media_id: str | None = None,
    language_hint: str | None = None,
) -> str:
    """Execute async STT + AI listing generation pipeline."""
    session_factory = ctx["session_factory"]
    async with session_factory() as session:
        job = await run_ai_generation_pipeline(
            session,
            ctx["redis"],
            ctx["storage"],
            ctx["settings"],
            job_id=UUID(job_id),
            image_media_id=UUID(image_media_id),
            voice_media_id=UUID(voice_media_id) if voice_media_id else None,
            language_hint=language_hint,
        )
        return job.status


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

    functions: ClassVar[list[Any]] = [
        ping_task,
        process_ai_listing_job,
        cleanup_expired_voice_clips,
    ]
    cron_jobs: ClassVar[list[Any]] = [
        cron(cleanup_expired_voice_clips, hour=3, minute=0),
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 2
    job_timeout = 180
