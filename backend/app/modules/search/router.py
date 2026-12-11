"""Search API endpoints."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.modules.auth.dependencies import AppSettings, DbSession, RedisClient
from app.modules.search.schemas import SearchResponse
from app.modules.search.service import search_listings

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("", response_model=SearchResponse)
async def search_marketplace(
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
    q: Annotated[str | None, Query(max_length=200)] = None,
    category_id: UUID | None = None,
    min_price_paise: Annotated[int | None, Query(ge=0)] = None,
    max_price_paise: Annotated[int | None, Query(ge=0)] = None,
    language: Literal["en", "hi", "ta"] | None = None,
    in_stock: bool = False,
    mode: Literal["hybrid", "fts", "semantic"] = "hybrid",
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchResponse:
    """Search published listings across en/hi/ta with FTS, trigram, pgvector, and facets."""
    return await search_listings(
        db,
        redis,
        settings,
        q=q,
        category_id=category_id,
        min_price_paise=min_price_paise,
        max_price_paise=max_price_paise,
        language=language,
        in_stock=in_stock,
        mode=mode,
        cursor=cursor,
        limit=limit,
    )
