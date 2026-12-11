"""Tests for authenticated SSE realtime events, Last-Event-ID resume, and hybrid search."""

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest
from app.core.config import Settings
from app.core.db import new_uuid7
from app.core.redis import create_redis_client
from app.core.security import create_access_token
from app.models import Category, Listing, User
from app.modules.realtime.service import publish_realtime_event
from app.modules.search.embeddings import (
    EMBEDDING_DIM,
    ONNXEmbeddingProvider,
    build_listing_search_text,
    get_embedding_provider,
)
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_realtime_sse_auth_replay_and_user_scoping(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    # Unauthenticated SSE rejected
    unauth = await client.get("/api/v1/realtime/events")
    assert unauth.status_code == 401

    buyer = User(id=new_uuid7(), role="buyer", email="rtbuyer@example.com", full_name="RT Buyer")
    other = User(id=new_uuid7(), role="buyer", email="rtother@example.com", full_name="RT Other")
    db_session.add_all([buyer, other])
    await db_session.commit()

    buyer_tok = create_access_token(user_id=buyer.id, role="buyer", settings=test_settings)
    other_tok = create_access_token(user_id=other.id, role="buyer", settings=test_settings)

    redis = create_redis_client(test_settings.redis_url)
    try:
        ev1 = await publish_realtime_event(
            redis,
            event_type="inventory.updated",
            payload={"slug": "pot-1", "stock_qty": 4},
        )
        ev2 = await publish_realtime_event(
            redis,
            event_type="order.updated",
            payload={"order_number": "KS-1001", "status": "paid"},
            target_user_ids=[buyer.id],
        )
        ev3 = await publish_realtime_event(
            redis,
            event_type="price.updated",
            payload={"slug": "pot-1", "price_paise": 52000},
        )
    finally:
        await redis.aclose()

    # Buyer resumes after ev1 -> receives both private order.updated (ev2) and public ev3
    resp_buyer = await client.get(
        "/api/v1/realtime/events?max_events=2",
        headers={"Authorization": f"Bearer {buyer_tok}", "Last-Event-ID": ev1},
    )
    assert resp_buyer.status_code == 200
    assert f"id: {ev2}" in resp_buyer.text
    assert "event: order.updated" in resp_buyer.text
    assert f"id: {ev3}" in resp_buyer.text

    # Other buyer resumes after ev1 -> receives ev3 ONLY, NOT buyer's private order.updated
    resp_other = await client.get(
        "/api/v1/realtime/events?max_events=1",
        headers={"Authorization": f"Bearer {other_tok}", "Last-Event-ID": ev1},
    )
    assert resp_other.status_code == 200
    assert "order.updated" not in resp_other.text
    assert f"id: {ev3}" in resp_other.text


@pytest.mark.asyncio
async def test_hybrid_multilingual_search_facets_cursor_and_cache(
    client: AsyncClient,
    db_session: AsyncSession,
    test_settings: Settings,
) -> None:
    seller = User(id=new_uuid7(), role="seller", phone="+919888888888", full_name="Search Seller")
    cat_pottery = Category(
        id=new_uuid7(),
        slug="pottery",
        name_en="Pottery",
        name_hi="मिट्टी",
        name_ta="மண்பாண்டம்",
    )
    cat_silk = Category(
        id=new_uuid7(),
        slug="handloom",
        name_en="Handloom",
        name_hi="हैंडलूम",
        name_ta="கைத்தறி",
    )
    db_session.add_all([seller, cat_pottery, cat_silk])
    await db_session.flush()

    embedder = get_embedding_provider("")
    items_spec = [
        (
            "terracotta-lamp-1",
            cat_pottery.id,
            "ta",
            "Handmade Terracotta Clay Lamp",
            "हस्तनिर्मित मिट्टी का दीया",
            "கையால் செய்யப்பட்ட சுடுமண் விளக்கு",
            45000,
            5,
        ),
        (
            "terracotta-pot-2",
            cat_pottery.id,
            "hi",
            "Earthen Clay Water Pot",
            "ठंडा मिट्टी का मटका",
            "குளிர்ந்த மண் பானை",
            75000,
            2,
        ),
        (
            "kanchipuram-silk-3",
            cat_silk.id,
            "ta",
            "Kanchipuram Pure Silk Saree",
            "कांचीपुरम शुद्ध रेशम साड़ी",
            "காஞ்சிபுரம் தூய பட்டுப் புடவை",
            850000,
            0,
        ),
    ]
    for slug, cat_id, lang, t_en, t_hi, t_ta, price, stock in items_spec:
        vec = embedder.embed(
            build_listing_search_text(
                title_en=t_en,
                title_hi=t_hi,
                title_ta=t_ta,
                description_en=t_en,
                description_hi=t_hi,
                description_ta=t_ta,
                tags_en=[],
                tags_hi=[],
                tags_ta=[],
            )
        )
        db_session.add(
            Listing(
                id=new_uuid7(),
                seller_id=seller.id,
                category_id=cat_id,
                slug=slug,
                status="published",
                source_language=lang,
                title_en=t_en,
                title_hi=t_hi,
                title_ta=t_ta,
                price_paise=price,
                stock_qty=stock,
                embedding=vec,
                published_at=datetime.now(UTC),
            )
        )
    await db_session.commit()

    # 1. Misspelled / transliterated English query ("teracota") via pg_trgm + pgvector
    res1 = await client.get("/api/v1/search?q=teracota")
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["cached"] is False
    assert any("terracotta" in item["slug"] for item in d1["items"])
    assert d1["facets"]["min_price_paise"] is not None

    # Repeat same query hits Redis cache
    res1_cached = await client.get("/api/v1/search?q=teracota")
    assert res1_cached.json()["cached"] is True

    # 2. Tamil query
    res_ta = await client.get("/api/v1/search?q=சுடுமண்")
    assert res_ta.status_code == 200
    assert any(item["slug"] == "terracotta-lamp-1" for item in res_ta.json()["items"])

    # 3. Hindi query
    res_hi = await client.get("/api/v1/search?q=मटका")
    assert res_hi.status_code == 200
    assert any(item["slug"] == "terracotta-pot-2" for item in res_hi.json()["items"])

    # 4. Semantic pgvector mode + transliteration hint ("pattu")
    res_sem = await client.get("/api/v1/search?q=pattu&mode=semantic")
    assert res_sem.status_code == 200
    assert res_sem.json()["items"][0]["slug"] == "kanchipuram-silk-3"

    # 5. Browse with in_stock filter and keyset cursor pagination (limit=1)
    p1 = await client.get("/api/v1/search?in_stock=true&limit=1")
    assert p1.status_code == 200
    p1_data = p1.json()
    assert len(p1_data["items"]) == 1
    assert p1_data["next_cursor"] is not None

    p2 = await client.get(f"/api/v1/search?in_stock=true&limit=1&cursor={p1_data['next_cursor']}")
    assert p2.status_code == 200
    p2_data = p2.json()
    assert len(p2_data["items"]) == 1
    assert p2_data["items"][0]["id"] != p1_data["items"][0]["id"]


def test_onnx_embedding_provider_wrapper(monkeypatch: pytest.MonkeyPatch) -> None:
    import onnxruntime as ort

    class FakeInput:
        name = "input"

    class FakeSession:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def get_inputs(self) -> list[FakeInput]:
            return [FakeInput()]

        def run(self, _out: Any, feeds: dict[str, Any]) -> list[Any]:
            arr = feeds["input"]
            return [np.asarray(arr, dtype=np.float32)]

    monkeypatch.setattr(ort, "InferenceSession", FakeSession)
    provider = ONNXEmbeddingProvider("unused.onnx")
    vec = provider.embed("Kanchipuram pattu saree")
    assert len(vec) == EMBEDDING_DIM
    assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-4
