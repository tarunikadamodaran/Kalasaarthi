"""Pydantic schemas for hybrid search, facets, and keyset pagination."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SearchHit(BaseModel):
    """Single marketplace listing hit returned by search."""

    id: UUID
    slug: str
    category_id: UUID | None
    source_language: str
    title_en: str
    title_hi: str
    title_ta: str
    price_paise: int
    currency: str
    stock_qty: int
    published_at: datetime | None
    score: float


class CategoryFacet(BaseModel):
    """Category count facet bucket."""

    category_id: UUID
    slug: str
    name_en: str
    name_hi: str
    name_ta: str
    count: int


class SearchFacets(BaseModel):
    """Aggregated filter facets for current search scope."""

    categories: list[CategoryFacet] = Field(default_factory=list)
    min_price_paise: int | None = None
    max_price_paise: int | None = None


class SearchResponse(BaseModel):
    """Paginated search response with facets and keyset cursor."""

    items: list[SearchHit]
    next_cursor: str | None = None
    facets: SearchFacets
    cached: bool = False
    mode: Literal["hybrid", "fts", "semantic"] = "hybrid"
