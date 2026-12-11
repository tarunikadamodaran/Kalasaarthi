"""Pydantic schemas for categories and multilingual artisan listings."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class CategoryCreate(BaseModel):
    """Category creation payload."""

    slug: str = Field(pattern=r"^[a-z0-9-]+$", max_length=80)
    name_en: str = Field(min_length=1, max_length=100)
    name_hi: str = Field(min_length=1, max_length=100)
    name_ta: str = Field(min_length=1, max_length=100)
    parent_id: UUID | None = None


class CategoryOut(BaseModel):
    """Category representation."""

    id: UUID
    slug: str
    name_en: str
    name_hi: str
    name_ta: str
    parent_id: UUID | None


class ListingCreate(BaseModel):
    """Create a draft multilingual listing."""

    category_id: UUID | None = None
    source_language: Literal["en", "hi", "ta"] = "en"
    title_en: str = Field(default="", max_length=200)
    title_hi: str = Field(default="", max_length=200)
    title_ta: str = Field(default="", max_length=200)
    description_en: str = Field(default="", max_length=5000)
    description_hi: str = Field(default="", max_length=5000)
    description_ta: str = Field(default="", max_length=5000)
    tags_en: list[str] = Field(default_factory=list, max_length=20)
    tags_hi: list[str] = Field(default_factory=list, max_length=20)
    tags_ta: list[str] = Field(default_factory=list, max_length=20)
    seo_meta: dict[str, Any] = Field(default_factory=dict)
    price_paise: int = Field(default=0, ge=0)
    stock_qty: int = Field(default=1, ge=0)
    media_ids: list[UUID] = Field(default_factory=list, max_length=8)


class ListingUpdate(BaseModel):
    """Update listing fields with optimistic locking version."""

    version: int = Field(ge=1)
    category_id: UUID | None = None
    title_en: str | None = Field(default=None, max_length=200)
    title_hi: str | None = Field(default=None, max_length=200)
    title_ta: str | None = Field(default=None, max_length=200)
    description_en: str | None = Field(default=None, max_length=5000)
    description_hi: str | None = Field(default=None, max_length=5000)
    description_ta: str | None = Field(default=None, max_length=5000)
    tags_en: list[str] | None = Field(default=None, max_length=20)
    tags_hi: list[str] | None = Field(default=None, max_length=20)
    tags_ta: list[str] | None = Field(default=None, max_length=20)
    seo_meta: dict[str, Any] | None = None
    price_paise: int | None = Field(default=None, ge=0)
    stock_qty: int | None = Field(default=None, ge=0)
    status: Literal["draft", "archived"] | None = None


class ListingMediaSummary(BaseModel):
    """Media summary embedded in listing responses."""

    id: UUID
    media_type: str
    object_key: str
    blurhash: str | None
    width: int | None
    height: int | None
    variants: dict[str, Any]
    status: str


class ListingOut(BaseModel):
    """Full listing response."""

    id: UUID
    seller_id: UUID
    category_id: UUID | None
    slug: str
    status: str
    version: int
    source_language: str
    title_en: str
    title_hi: str
    title_ta: str
    description_en: str
    description_hi: str
    description_ta: str
    tags_en: list[str]
    tags_hi: list[str]
    tags_ta: list[str]
    seo_meta: dict[str, Any]
    price_paise: int
    currency: str
    stock_qty: int
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    media: list[ListingMediaSummary] = Field(default_factory=list)
