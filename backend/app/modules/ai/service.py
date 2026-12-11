"""AI listing generation orchestration, quotas, caching, SSE progress, and edit metrics."""

import hashlib
import json
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from prometheus_client import Counter, Histogram
from rapidfuzz.distance import Levenshtein
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.logging import get_logger
from app.models import AIGeneration, Category, Listing, ListingMedia, User
from app.modules.ai.prompts import DEFAULT_PROMPT_VERSION, load_prompt_template
from app.modules.ai.providers import (
    AIProvider,
    AIProviderError,
    RedisCircuitBreaker,
    get_ai_provider,
)
from app.modules.ai.schemas import (
    AcceptGenerationRequest,
    GeneratedListingPayload,
    GenerateListingRequest,
)
from app.modules.ai.stt import STTProvider, get_stt_provider
from app.modules.auth.service import write_audit_log
from app.modules.listings.schemas import ListingCreate
from app.modules.listings.service import create_listing
from app.modules.media.storage import S3Storage

logger = get_logger(__name__)

AI_GENERATIONS_TOTAL = Counter(
    "kalasaarthi_ai_generations_total",
    "Total AI listing generations by status and provider",
    ["status", "provider"],
)
AI_DURATION_SECONDS = Histogram(
    "kalasaarthi_ai_generation_duration_seconds",
    "AI pipeline stage latencies in seconds",
    ["stage"],
)


def job_channel(job_id: UUID) -> str:
    """Return Redis pub/sub channel name for an AI generation job."""
    return f"ai:job:{job_id}"


async def publish_job_event(
    redis: Redis,
    *,
    job_id: UUID,
    status_value: str,
    progress_pct: int,
    detail: str = "",
) -> None:
    """Publish a structured progress event for SSE subscribers."""
    event = {
        "job_id": str(job_id),
        "status": status_value,
        "progress_pct": progress_pct,
        "detail": detail,
        "ts": datetime.now(UTC).isoformat(),
    }
    await redis.publish(job_channel(job_id), json.dumps(event))


async def enforce_daily_ai_quota(
    redis: Redis,
    *,
    seller_id: UUID,
    daily_limit: int,
) -> None:
    """Enforce per-seller daily AI generation quota."""
    day_key = datetime.now(UTC).strftime("%Y-%m-%d")
    quota_key = f"ai:quota:{seller_id}:{day_key}"
    used = await redis.incr(quota_key)
    if used == 1:
        await redis.expire(quota_key, 86400)
    if used > daily_limit:
        await redis.decr(quota_key)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Daily AI generation quota ({daily_limit}) exceeded",
        )


def compute_input_hash(
    *,
    image_object_key: str,
    voice_object_key: str | None,
    transcript_hint: str | None,
    language_hint: str | None,
    prompt_version: str,
) -> str:
    """Deterministic SHA-256 hash of AI pipeline inputs for caching."""
    raw = "|".join(
        [
            image_object_key,
            voice_object_key or "",
            (transcript_hint or "").strip(),
            language_hint or "auto",
            prompt_version,
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_ai_generation_job(
    db: AsyncSession,
    redis: Redis,
    *,
    seller: User,
    payload: GenerateListingRequest,
    settings: Settings,
) -> tuple[AIGeneration, bool]:
    """Create or return idempotent AIGeneration job and check seller quota."""
    idem_key = payload.idempotency_key or str(new_uuid7())
    existing = await db.scalar(select(AIGeneration).where(AIGeneration.idempotency_key == idem_key))
    if existing is not None:
        if existing.seller_id != seller.id and seller.role != "admin":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
        return existing, False

    image_media = await db.scalar(
        select(ListingMedia).where(
            ListingMedia.id == payload.image_media_id,
            ListingMedia.media_type == "image",
            ListingMedia.status == "ready",
            ListingMedia.deleted_at.is_(None),
        )
    )
    if image_media is None or (image_media.uploader_id != seller.id and seller.role != "admin"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmed product image not found",
        )

    voice_media: ListingMedia | None = None
    if payload.voice_media_id is not None:
        voice_media = await db.scalar(
            select(ListingMedia).where(
                ListingMedia.id == payload.voice_media_id,
                ListingMedia.media_type == "voice",
                ListingMedia.status == "ready",
                ListingMedia.deleted_at.is_(None),
            )
        )
        if voice_media is None or (voice_media.uploader_id != seller.id and seller.role != "admin"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Confirmed voice clip not found",
            )
    elif not (payload.transcript_hint and payload.transcript_hint.strip()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide either voice_media_id or transcript_hint",
        )

    await enforce_daily_ai_quota(
        redis,
        seller_id=seller.id,
        daily_limit=settings.ai_daily_quota_per_seller,
    )

    input_hash = compute_input_hash(
        image_object_key=image_media.object_key,
        voice_object_key=voice_media.object_key if voice_media else None,
        transcript_hint=payload.transcript_hint,
        language_hint=payload.language_hint,
        prompt_version=DEFAULT_PROMPT_VERSION,
    )

    job = AIGeneration(
        id=new_uuid7(),
        seller_id=seller.id,
        idempotency_key=idem_key,
        prompt_version=DEFAULT_PROMPT_VERSION,
        model=settings.gemini_model if settings.ai_provider == "gemini" else "mock-artisan-v1",
        source_language=payload.language_hint,
        input_hash=input_hash,
        transcript=payload.transcript_hint.strip() if payload.transcript_hint else None,
        status="queued",
    )
    db.add(job)
    await write_audit_log(
        db,
        actor_id=seller.id,
        action="ai.job_queued",
        resource_type="ai_generation",
        resource_id=str(job.id),
    )
    await db.commit()
    await db.refresh(job)
    await publish_job_event(redis, job_id=job.id, status_value="queued", progress_pct=10)
    return job, True


async def run_ai_generation_pipeline(
    db: AsyncSession,
    redis: Redis,
    storage: S3Storage,
    settings: Settings,
    *,
    job_id: UUID,
    image_media_id: UUID,
    voice_media_id: UUID | None = None,
    language_hint: str | None = None,
    stt_provider: STTProvider | None = None,
    ai_provider: AIProvider | None = None,
) -> AIGeneration:
    """Execute STT -> hardened prompt -> AIProvider -> Pydantic validation -> cache."""
    job = await db.scalar(select(AIGeneration).where(AIGeneration.id == job_id))
    if job is None:
        raise ValueError(f"AI job {job_id} not found")

    total_start = time.perf_counter()
    resolved_ai = ai_provider or get_ai_provider(settings)
    resolved_stt = stt_provider or get_stt_provider(settings)
    breaker = RedisCircuitBreaker(redis)

    try:
        # Check content-hash cache first
        cache_key = f"ai:cache:{job.input_hash}"
        cached_raw = await redis.get(cache_key)
        if cached_raw:
            cached_data = json.loads(cached_raw)
            validated = GeneratedListingPayload.model_validate(cached_data["output"])
            job.transcript = cached_data.get("transcript", job.transcript)
            job.source_language = validated.source_language
            job.output_json = validated.model_dump()
            job.stt_duration_ms = 0
            job.latency_ms = 1
            job.status = "completed"
            await db.commit()
            await db.refresh(job)
            await publish_job_event(
                redis,
                job_id=job.id,
                status_value="completed",
                progress_pct=100,
                detail="cache_hit",
            )
            AI_GENERATIONS_TOTAL.labels(status="cache_hit", provider=resolved_ai.model_name).inc()
            return job

        # Step 1: STT if voice_media_id provided
        transcript = job.transcript or ""
        detected_lang = language_hint or job.source_language
        if voice_media_id is not None:
            job.status = "transcribing"
            await db.commit()
            await publish_job_event(
                redis, job_id=job.id, status_value="transcribing", progress_pct=30
            )
            voice_media = await db.scalar(
                select(ListingMedia).where(ListingMedia.id == voice_media_id)
            )
            if voice_media is None:
                raise AIProviderError("Voice media missing during processing")
            audio_bytes = await storage.get_object_bytes(voice_media.object_key)
            stt_res = await resolved_stt.transcribe(audio_bytes, language_hint=language_hint)
            transcript = stt_res.text
            detected_lang = stt_res.language
            job.transcript = transcript
            job.source_language = detected_lang
            job.stt_duration_ms = stt_res.duration_ms
            AI_DURATION_SECONDS.labels(stage="stt").observe(stt_res.duration_ms / 1000.0)

        # Step 2: Multimodal listing generation
        job.status = "generating"
        await db.commit()
        await publish_job_event(redis, job_id=job.id, status_value="generating", progress_pct=65)

        image_media = await db.scalar(select(ListingMedia).where(ListingMedia.id == image_media_id))
        if image_media is None:
            raise AIProviderError("Image media missing during processing")
        image_bytes = await storage.get_object_bytes(image_media.object_key)

        await breaker.ensure_closed()
        _, system_prompt = load_prompt_template(job.prompt_version)

        try:
            ai_res = await resolved_ai.generate_listing(
                image_bytes=image_bytes,
                image_mime=image_media.mime_type,
                transcript=transcript,
                language_hint=detected_lang,
                system_prompt=system_prompt,
            )
            await breaker.record_success()
        except Exception:
            await breaker.record_failure()
            raise

        job.model = ai_res.model
        job.source_language = ai_res.payload.source_language
        job.latency_ms = ai_res.latency_ms
        job.prompt_tokens = ai_res.prompt_tokens
        job.completion_tokens = ai_res.completion_tokens
        job.output_json = ai_res.payload.model_dump()
        job.status = "completed"
        await db.commit()
        await db.refresh(job)

        await redis.set(
            cache_key,
            json.dumps({"transcript": transcript, "output": job.output_json}),
            ex=86400,
        )
        AI_DURATION_SECONDS.labels(stage="llm").observe(ai_res.latency_ms / 1000.0)
        AI_DURATION_SECONDS.labels(stage="total").observe(time.perf_counter() - total_start)
        AI_GENERATIONS_TOTAL.labels(status="completed", provider=ai_res.model).inc()
        await publish_job_event(redis, job_id=job.id, status_value="completed", progress_pct=100)
        return job

    except Exception as exc:
        logger.warning("ai_pipeline_failed", job_id=str(job_id), error=str(exc))
        job.status = "failed"
        job.error_message = str(exc)[:500]
        await db.commit()
        await db.refresh(job)
        AI_GENERATIONS_TOTAL.labels(status="failed", provider=resolved_ai.model_name).inc()
        await publish_job_event(
            redis, job_id=job.id, status_value="failed", progress_pct=100, detail=str(exc)
        )
        return job


def compute_edit_distance(
    original_output: dict[str, Any], edited_payload: AcceptGenerationRequest
) -> int:
    """Measure character-level Levenshtein edit distance between AI output and artisan edits."""
    orig_en = original_output.get("en", {})
    orig_hi = original_output.get("hi", {})
    orig_ta = original_output.get("ta", {})
    original_canonical = "\n".join(
        [
            str(orig_en.get("title", "")),
            str(orig_en.get("description", "")),
            str(orig_hi.get("title", "")),
            str(orig_hi.get("description", "")),
            str(orig_ta.get("title", "")),
            str(orig_ta.get("description", "")),
        ]
    )
    edited_canonical = "\n".join(
        [
            edited_payload.title_en.strip(),
            edited_payload.description_en.strip(),
            edited_payload.title_hi.strip(),
            edited_payload.description_hi.strip(),
            edited_payload.title_ta.strip(),
            edited_payload.description_ta.strip(),
        ]
    )
    return int(Levenshtein.distance(original_canonical, edited_canonical))


async def accept_ai_generation(
    db: AsyncSession,
    *,
    job: AIGeneration,
    seller: User,
    payload: AcceptGenerationRequest,
    image_media_id: UUID | None = None,
) -> tuple[Listing, int]:
    """Save artisan-reviewed listing draft and record edit distance quality metric."""
    if job.status != "completed" or job.output_json is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="AI generation job is not completed yet",
        )

    resolved_cat_id = payload.category_id
    if resolved_cat_id is None:
        suggested_slug = str(job.output_json.get("suggested_category_slug", ""))
        if suggested_slug:
            cat = await db.scalar(
                select(Category).where(
                    Category.slug == suggested_slug, Category.deleted_at.is_(None)
                )
            )
            if cat is not None:
                resolved_cat_id = cat.id

    media_ids = [image_media_id] if image_media_id else []
    listing = await create_listing(
        db,
        seller=seller,
        payload=ListingCreate(
            category_id=resolved_cat_id,
            source_language=payload.source_language,
            title_en=payload.title_en,
            title_hi=payload.title_hi,
            title_ta=payload.title_ta,
            description_en=payload.description_en,
            description_hi=payload.description_hi,
            description_ta=payload.description_ta,
            tags_en=payload.tags_en,
            tags_hi=payload.tags_hi,
            tags_ta=payload.tags_ta,
            seo_meta=dict(payload.seo_meta),
            price_paise=payload.price_paise,
            stock_qty=payload.stock_qty,
            media_ids=media_ids,
        ),
    )

    edit_dist = compute_edit_distance(job.output_json, payload)
    job.listing_id = listing.id
    job.edited_output_json = payload.model_dump(mode="json")
    job.edit_distance = edit_dist
    await db.commit()
    return listing, edit_dist
