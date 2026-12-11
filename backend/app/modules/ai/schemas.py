"""Pydantic schemas for AI listing generation, validation, and artisan edits."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class LocalizedFields(BaseModel):
    """Localized title, description, and search tags for one language."""

    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    tags: list[str] = Field(min_length=1, max_length=12)


class SEOMeta(BaseModel):
    """Structured SEO metadata for SSR product pages."""

    meta_title: str = Field(min_length=5, max_length=160)
    meta_description: str = Field(min_length=15, max_length=320)
    keywords: list[str] = Field(min_length=1, max_length=15)


class GeneratedListingPayload(BaseModel):
    """Strict Pydantic schema enforced on all AIProvider outputs."""

    source_language: Literal["en", "hi", "ta"]
    suggested_category_slug: str = Field(pattern=r"^[a-z0-9-]+$", max_length=80)
    suggested_price_paise: int = Field(ge=100)
    en: LocalizedFields
    hi: LocalizedFields
    ta: LocalizedFields
    seo_meta: SEOMeta


class GenerateListingRequest(BaseModel):
    """Request to asynchronously generate a listing from photo + voice/transcript."""

    image_media_id: UUID
    voice_media_id: UUID | None = None
    transcript_hint: str | None = Field(default=None, max_length=4000)
    language_hint: Literal["en", "hi", "ta"] | None = None
    idempotency_key: str | None = Field(default=None, min_length=8, max_length=128)


class AIJobOut(BaseModel):
    """AI generation job status and output payload."""

    id: UUID
    status: str
    prompt_version: str
    model: str
    source_language: str | None
    transcript: str | None
    stt_duration_ms: int | None
    latency_ms: int | None
    output_json: dict[str, object] | None
    error_message: str | None
    listing_id: UUID | None
    created_at: datetime


class AcceptGenerationRequest(BaseModel):
    """Artisan-reviewed and potentially edited listing payload before saving draft."""

    category_id: UUID | None = None
    source_language: Literal["en", "hi", "ta"]
    title_en: str = Field(min_length=1, max_length=200)
    title_hi: str = Field(min_length=1, max_length=200)
    title_ta: str = Field(min_length=1, max_length=200)
    description_en: str = Field(min_length=1, max_length=5000)
    description_hi: str = Field(min_length=1, max_length=5000)
    description_ta: str = Field(min_length=1, max_length=5000)
    tags_en: list[str] = Field(default_factory=list, max_length=20)
    tags_hi: list[str] = Field(default_factory=list, max_length=20)
    tags_ta: list[str] = Field(default_factory=list, max_length=20)
    seo_meta: dict[str, object] = Field(default_factory=dict)
    price_paise: int = Field(ge=100)
    stock_qty: int = Field(default=1, ge=0)


class AcceptGenerationResponse(BaseModel):
    """Result of accepting an AI generation into a draft listing."""

    generation_id: UUID
    listing_id: UUID
    edit_distance: int
