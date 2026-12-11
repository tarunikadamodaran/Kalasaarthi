"""Hybrid PostgreSQL FTS + pg_trgm + unaccent + pgvector search with Redis cache."""

import base64
import hashlib
import json
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.modules.search.embeddings import get_embedding_provider
from app.modules.search.schemas import (
    CategoryFacet,
    SearchFacets,
    SearchHit,
    SearchResponse,
)

SEARCH_CACHE_VERSION_KEY = "kalasaarthi:search:cache_ver"


async def invalidate_search_cache(redis: Redis) -> None:
    """Bump search cache version key so stale search pages expire immediately."""
    await redis.incr(SEARCH_CACHE_VERSION_KEY)


def _encode_cursor(sort_val: float | str, listing_id: UUID) -> str:
    raw = json.dumps({"s": sort_val, "id": str(listing_id)}).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str | None) -> tuple[float | str, UUID] | None:
    if not cursor:
        return None
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        return data["s"], UUID(str(data["id"]))
    except Exception:
        return None


def _format_pgvector(vec: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in vec) + "]"


async def search_listings(
    db: AsyncSession,
    redis: Redis,
    settings: Settings,
    *,
    q: str | None = None,
    category_id: UUID | None = None,
    min_price_paise: int | None = None,
    max_price_paise: int | None = None,
    language: Literal["en", "hi", "ta"] | None = None,
    in_stock: bool = False,
    mode: Literal["hybrid", "fts", "semantic"] = "hybrid",
    cursor: str | None = None,
    limit: int = 20,
) -> SearchResponse:
    """Execute multilingual search with trigram tolerance, pgvector, facets, and keyset paging."""
    cleaned_q = (q or "").strip()
    cache_ver = await redis.get(SEARCH_CACHE_VERSION_KEY) or "0"
    cache_payload = json.dumps(
        {
            "v": cache_ver,
            "q": cleaned_q,
            "cat": str(category_id) if category_id else None,
            "minp": min_price_paise,
            "maxp": max_price_paise,
            "lang": language,
            "stock": in_stock,
            "mode": mode,
            "cursor": cursor,
            "limit": limit,
        },
        sort_keys=True,
    )
    cache_key = f"kalasaarthi:search:{hashlib.sha256(cache_payload.encode('utf-8')).hexdigest()}"
    cached_json = await redis.get(cache_key)
    if cached_json:
        resp = SearchResponse.model_validate_json(cached_json)
        resp.cached = True
        return resp

    where_clauses = ["l.status = 'published'", "l.deleted_at IS NULL"]
    params: dict[str, Any] = {"limit_plus": limit + 1}

    if category_id is not None:
        where_clauses.append("l.category_id = :category_id")
        params["category_id"] = str(category_id)
    if min_price_paise is not None:
        where_clauses.append("l.price_paise >= :min_price_paise")
        params["min_price_paise"] = min_price_paise
    if max_price_paise is not None:
        where_clauses.append("l.price_paise <= :max_price_paise")
        params["max_price_paise"] = max_price_paise
    if language is not None:
        where_clauses.append("l.source_language = :language")
        params["language"] = language
    if in_stock:
        where_clauses.append("l.stock_qty > 0")

    decoded_cursor = _decode_cursor(cursor)

    if cleaned_q:
        embedder = get_embedding_provider(settings.embedding_onnx_model_path)
        q_vec = _format_pgvector(embedder.embed(cleaned_q))
        params["q"] = cleaned_q
        params["q_vec"] = q_vec

        fts_expr = (
            "ts_rank_cd("
            "to_tsvector('simple', coalesce(l.title_en, '') || ' ' || "
            "coalesce(l.title_hi, '') || ' ' || coalesce(l.title_ta, '') || ' ' || "
            "coalesce(l.description_en, '') || ' ' || coalesce(l.description_hi, '') || ' ' || "
            "coalesce(l.description_ta, '')), "
            "plainto_tsquery('simple', unaccent(:q))"
            ")"
        )
        trgm_expr = (
            "GREATEST("
            "similarity(unaccent(l.title_en), unaccent(:q)), "
            "similarity(l.title_hi, :q), "
            "similarity(l.title_ta, :q)"
            ")"
        )
        vec_expr = (
            "CASE WHEN l.embedding IS NOT NULL "
            "THEN GREATEST(0.0, 1.0 - (l.embedding <=> CAST(:q_vec AS vector))) "
            "ELSE 0.0 END"
        )

        if mode == "fts":
            score_expr = f"({fts_expr} + ({trgm_expr} * 0.8))"
            match_filter = f"(({fts_expr}) > 0 OR ({trgm_expr}) > 0.12)"
        elif mode == "semantic":
            score_expr = f"({vec_expr})"
            match_filter = "l.embedding IS NOT NULL"
        else:
            score_expr = f"(({fts_expr} * 0.45) + ({trgm_expr} * 0.35) + ({vec_expr} * 0.40))"
            match_filter = (
                f"(({fts_expr}) > 0 OR ({trgm_expr}) > 0.12 OR "
                "(l.embedding IS NOT NULL AND (l.embedding <=> CAST(:q_vec AS vector)) < 0.78))"
            )
        where_clauses.append(match_filter)
    else:
        score_expr = "EXTRACT(EPOCH FROM COALESCE(l.published_at, l.created_at))"

    where_sql = " AND ".join(where_clauses)

    cursor_clause = ""
    if decoded_cursor is not None:
        c_score, c_id = decoded_cursor
        params["cursor_score"] = float(c_score)
        params["cursor_id"] = str(c_id)
        cursor_clause = (
            "WHERE (scored.score < :cursor_score "
            "OR (scored.score = :cursor_score AND scored.id < CAST(:cursor_id AS uuid)))"
        )

    sql = text(
        f"""
        WITH scored AS (
            SELECT
                l.id,
                l.slug,
                l.category_id,
                l.source_language,
                l.title_en,
                l.title_hi,
                l.title_ta,
                l.price_paise,
                l.currency,
                l.stock_qty,
                l.published_at,
                ({score_expr})::float AS score
            FROM listings l
            WHERE {where_sql}
        )
        SELECT *
        FROM scored
        {cursor_clause}
        ORDER BY scored.score DESC, scored.id DESC
        LIMIT :limit_plus
        """  # noqa: S608
    )

    rows = (await db.execute(sql, params)).mappings().all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]

    items = [
        SearchHit(
            id=row["id"],
            slug=row["slug"],
            category_id=row["category_id"],
            source_language=row["source_language"],
            title_en=row["title_en"],
            title_hi=row["title_hi"],
            title_ta=row["title_ta"],
            price_paise=row["price_paise"],
            currency=row["currency"],
            stock_qty=row["stock_qty"],
            published_at=(
                row["published_at"]
                if isinstance(row["published_at"], datetime) or row["published_at"] is None
                else None
            ),
            score=round(float(row["score"]), 6),
        )
        for row in page_rows
    ]

    next_cursor: str | None = None
    if has_more and items:
        last = items[-1]
        next_cursor = _encode_cursor(last.score, last.id)

    # Compute facets across matching filter set (excluding cursor)
    facet_cat_sql = text(
        f"""
        SELECT
            c.id AS category_id,
            c.slug,
            c.name_en,
            c.name_hi,
            c.name_ta,
            COUNT(l.id)::int AS count
        FROM listings l
        JOIN categories c ON c.id = l.category_id AND c.deleted_at IS NULL
        WHERE {where_sql}
        GROUP BY c.id, c.slug, c.name_en, c.name_hi, c.name_ta
        ORDER BY count DESC, c.name_en ASC
        """  # noqa: S608
    )
    facet_price_sql = text(
        f"""
        SELECT
            MIN(l.price_paise)::bigint AS min_price_paise,
            MAX(l.price_paise)::bigint AS max_price_paise
        FROM listings l
        WHERE {where_sql}
        """  # noqa: S608
    )
    cat_rows = (await db.execute(facet_cat_sql, params)).mappings().all()
    price_row = (await db.execute(facet_price_sql, params)).mappings().first()

    facets = SearchFacets(
        categories=[
            CategoryFacet(
                category_id=r["category_id"],
                slug=r["slug"],
                name_en=r["name_en"],
                name_hi=r["name_hi"],
                name_ta=r["name_ta"],
                count=int(r["count"]),
            )
            for r in cat_rows
        ],
        min_price_paise=int(price_row["min_price_paise"])
        if price_row and price_row["min_price_paise"] is not None
        else None,
        max_price_paise=int(price_row["max_price_paise"])
        if price_row and price_row["max_price_paise"] is not None
        else None,
    )

    response = SearchResponse(
        items=items,
        next_cursor=next_cursor,
        facets=facets,
        cached=False,
        mode=mode,
    )
    await redis.set(cache_key, response.model_dump_json(), ex=60)
    return response
