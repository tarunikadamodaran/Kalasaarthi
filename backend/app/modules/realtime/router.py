"""Authenticated SSE endpoint with heartbeats and Last-Event-ID resume."""

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Header, Query, Request
from fastapi.responses import StreamingResponse

from app.modules.auth.dependencies import CurrentUser, RedisClient
from app.modules.realtime.service import (
    REALTIME_PUBSUB_CHANNEL,
    format_sse_event,
    is_event_visible_to_user,
    replay_events_since,
)

router = APIRouter(prefix="/api/v1/realtime", tags=["realtime"])


@router.get("/events")
async def stream_realtime_events(
    request: Request,
    current_user: CurrentUser,
    redis: RedisClient,
    last_event_id_hdr: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    last_event_id_qs: Annotated[str | None, Query(alias="last_event_id")] = None,
    max_events: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> StreamingResponse:
    """Stream inventory, price, and user-scoped order updates over SSE."""
    resume_id = (last_event_id_hdr or last_event_id_qs or "").strip()
    heartbeat_interval = float(getattr(request.app.state, "sse_heartbeat_seconds", 15.0))
    user_id = current_user.id
    role = current_user.role

    async def event_generator() -> AsyncIterator[str]:
        sent = 0
        if resume_id:
            missed = await replay_events_since(
                redis,
                last_event_id=resume_id,
                user_id=user_id,
                role=role,
            )
            for item in missed:
                yield format_sse_event(item)
                sent += 1
                if max_events is not None and sent >= max_events:
                    return

        yield ": connected\n\n"

        pubsub = redis.pubsub()
        await pubsub.subscribe(REALTIME_PUBSUB_CHANNEL)
        last_heartbeat = asyncio.get_running_loop().time()
        try:
            while True:
                if await request.is_disconnected():
                    break
                msg: dict[str, Any] | None = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=0.5,
                )
                if msg and isinstance(msg.get("data"), str):
                    envelope: dict[str, Any] = json.loads(msg["data"])
                    if is_event_visible_to_user(envelope, user_id=user_id, role=role):
                        yield format_sse_event(envelope)
                        sent += 1
                        last_heartbeat = asyncio.get_running_loop().time()
                        if max_events is not None and sent >= max_events:
                            break
                else:
                    now = asyncio.get_running_loop().time()
                    if now - last_heartbeat >= heartbeat_interval:
                        yield ": heartbeat\n\n"
                        last_heartbeat = now
        finally:
            await pubsub.unsubscribe(REALTIME_PUBSUB_CHANNEL)
            close_fn = getattr(pubsub, "aclose", pubsub.close)
            await close_fn()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/catalog")
async def stream_public_catalog_events(
    request: Request,
    redis: RedisClient,
    max_events: Annotated[int | None, Query(ge=1, le=100)] = None,
) -> StreamingResponse:
    """Public SSE stream for non-PII storefront inventory and price updates."""
    heartbeat_interval = float(getattr(request.app.state, "sse_heartbeat_seconds", 15.0))

    async def event_generator() -> AsyncIterator[str]:
        sent = 0
        yield ": connected\n\n"
        pubsub = redis.pubsub()
        await pubsub.subscribe(REALTIME_PUBSUB_CHANNEL)
        last_heartbeat = asyncio.get_running_loop().time()
        try:
            while True:
                if await request.is_disconnected():
                    break
                msg: dict[str, Any] | None = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=0.5,
                )
                if msg and isinstance(msg.get("data"), str):
                    envelope: dict[str, Any] = json.loads(msg["data"])
                    if envelope.get("targets") is None:
                        yield format_sse_event(envelope)
                        sent += 1
                        last_heartbeat = asyncio.get_running_loop().time()
                        if max_events is not None and sent >= max_events:
                            break
                else:
                    now = asyncio.get_running_loop().time()
                    if now - last_heartbeat >= heartbeat_interval:
                        yield ": heartbeat\n\n"
                        last_heartbeat = now
        finally:
            await pubsub.unsubscribe(REALTIME_PUBSUB_CHANNEL)
            close_fn = getattr(pubsub, "aclose", pubsub.close)
            await close_fn()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
