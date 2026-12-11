"""AI listing generation REST and SSE streaming routes."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any
from uuid import UUID

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.core.config import Settings
from app.models import AIGeneration, User
from app.modules.ai.schemas import (
    AcceptGenerationRequest,
    AcceptGenerationResponse,
    AIJobOut,
    GenerateListingRequest,
)
from app.modules.ai.service import (
    accept_ai_generation,
    create_ai_generation_job,
    job_channel,
    run_ai_generation_pipeline,
)
from app.modules.auth.dependencies import (
    AppSettings,
    DbSession,
    RedisClient,
    require_roles,
)
from app.modules.media.router import StorageDep

router = APIRouter(prefix="/api/v1/ai", tags=["ai"])

SellerOrAdmin = Annotated[User, Depends(require_roles("seller", "admin"))]


def _job_out(job: AIGeneration) -> AIJobOut:
    return AIJobOut(
        id=job.id,
        status=job.status,
        prompt_version=job.prompt_version,
        model=job.model,
        source_language=job.source_language,
        transcript=job.transcript,
        stt_duration_ms=job.stt_duration_ms,
        latency_ms=job.latency_ms,
        output_json=job.output_json,
        error_message=job.error_message,
        listing_id=job.listing_id,
        created_at=job.created_at,
    )


async def _enqueue_ai_job(
    settings: Settings,
    *,
    job_id: UUID,
    image_media_id: UUID,
    voice_media_id: UUID | None,
    language_hint: str | None,
) -> None:
    pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        await pool.enqueue_job(
            "process_ai_listing_job",
            str(job_id),
            str(image_media_id),
            str(voice_media_id) if voice_media_id else None,
            language_hint,
        )
    finally:
        await pool.aclose()


@router.post("/listings/generate", response_model=AIJobOut, status_code=status.HTTP_202_ACCEPTED)
async def generate_listing(
    payload: GenerateListingRequest,
    current_user: SellerOrAdmin,
    db: DbSession,
    redis: RedisClient,
    storage: StorageDep,
    settings: AppSettings,
    inline: Annotated[bool, Query()] = False,
) -> AIJobOut:
    """Enqueue (or execute inline when requested in dev/test) an AI listing job."""
    job, created = await create_ai_generation_job(
        db,
        redis,
        seller=current_user,
        payload=payload,
        settings=settings,
    )
    if created:
        if inline:
            job = await run_ai_generation_pipeline(
                db,
                redis,
                storage,
                settings,
                job_id=job.id,
                image_media_id=payload.image_media_id,
                voice_media_id=payload.voice_media_id,
                language_hint=payload.language_hint,
            )
        else:
            await _enqueue_ai_job(
                settings,
                job_id=job.id,
                image_media_id=payload.image_media_id,
                voice_media_id=payload.voice_media_id,
                language_hint=payload.language_hint,
            )
    return _job_out(job)


@router.get("/jobs/{job_id}", response_model=AIJobOut)
async def get_ai_job(
    job_id: UUID,
    current_user: SellerOrAdmin,
    db: DbSession,
) -> AIJobOut:
    """Fetch status and generated payload for an AI listing job."""
    job = await db.scalar(select(AIGeneration).where(AIGeneration.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found")
    if job.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not job owner")
    return _job_out(job)


@router.get("/jobs/{job_id}/stream")
async def stream_ai_job(
    job_id: UUID,
    request: Request,
    current_user: SellerOrAdmin,
    db: DbSession,
    redis: RedisClient,
) -> StreamingResponse:
    """Stream AI job progress events over Server-Sent Events (SSE)."""
    job = await db.scalar(select(AIGeneration).where(AIGeneration.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found")
    if job.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not job owner")

    initial_status = job.status

    async def event_generator() -> AsyncIterator[str]:
        initial = {
            "job_id": str(job_id),
            "status": initial_status,
            "progress_pct": 100 if initial_status in ("completed", "failed") else 10,
        }
        yield f"event: status\ndata: {json.dumps(initial)}\n\n"
        if initial_status in ("completed", "failed"):
            return

        pubsub = redis.pubsub()
        await pubsub.subscribe(job_channel(job_id))
        try:
            while True:
                if await request.is_disconnected():
                    break
                message: dict[str, Any] | None = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if message and isinstance(message.get("data"), str):
                    yield f"event: status\ndata: {message['data']}\n\n"
                    parsed = json.loads(message["data"])
                    if parsed.get("status") in ("completed", "failed"):
                        break
                else:
                    yield ": heartbeat\n\n"
                    await asyncio.sleep(0.1)
        finally:
            await pubsub.unsubscribe(job_channel(job_id))
            close_fn = getattr(pubsub, "aclose", pubsub.close)
            await close_fn()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/jobs/{job_id}/accept", response_model=AcceptGenerationResponse)
async def accept_job(
    job_id: UUID,
    payload: AcceptGenerationRequest,
    current_user: SellerOrAdmin,
    db: DbSession,
    image_media_id: Annotated[UUID | None, Query()] = None,
) -> AcceptGenerationResponse:
    """Save artisan-edited listing draft and log edit distance metric."""
    job = await db.scalar(select(AIGeneration).where(AIGeneration.id == job_id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="AI job not found")
    if job.seller_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not job owner")

    listing, edit_dist = await accept_ai_generation(
        db,
        job=job,
        seller=current_user,
        payload=payload,
        image_media_id=image_media_id,
    )
    return AcceptGenerationResponse(
        generation_id=job.id,
        listing_id=listing.id,
        edit_distance=edit_dist,
    )
