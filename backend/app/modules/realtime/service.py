"""Redis Pub/Sub + Stream event publishing and Last-Event-ID replay helpers."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

REALTIME_PUBSUB_CHANNEL = "kalasaarthi:realtime:pubsub"
REALTIME_STREAM_KEY = "kalasaarthi:realtime:stream"


async def publish_realtime_event(
    redis: Redis,
    *,
    event_type: str,
    payload: dict[str, Any],
    target_user_ids: list[UUID] | None = None,
) -> str:
    """Persist an event in the bounded Redis Stream and broadcast over Pub/Sub."""
    targets = [str(uid) for uid in target_user_ids] if target_user_ids else None
    envelope_body = {
        "event": event_type,
        "data": payload,
        "targets": targets,
        "ts": datetime.now(UTC).isoformat(),
    }
    serialized_body = json.dumps(envelope_body)
    stream_id: str = await redis.xadd(
        REALTIME_STREAM_KEY,
        {"payload": serialized_body},
        maxlen=1000,
        approximate=True,
    )
    envelope_body["id"] = stream_id
    await redis.publish(REALTIME_PUBSUB_CHANNEL, json.dumps(envelope_body))
    return stream_id


def is_event_visible_to_user(
    envelope: dict[str, Any],
    *,
    user_id: UUID,
    role: str,
) -> bool:
    """Check whether a realtime event should be delivered to the given user."""
    targets = envelope.get("targets")
    if targets is None:
        return True
    if role == "admin":
        return True
    return str(user_id) in targets


def format_sse_event(envelope: dict[str, Any]) -> str:
    """Format an event envelope into standard Server-Sent Events wire text."""
    event_id = str(envelope.get("id", ""))
    event_type = str(envelope.get("event", "message"))
    data_json = json.dumps(
        {
            "id": event_id,
            "type": event_type,
            "payload": envelope.get("data", {}),
            "ts": envelope.get("ts"),
        }
    )
    return f"id: {event_id}\nevent: {event_type}\ndata: {data_json}\n\n"


async def replay_events_since(
    redis: Redis,
    *,
    last_event_id: str,
    user_id: UUID,
    role: str,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Fetch missed events from Redis Stream strictly after Last-Event-ID."""
    if not last_event_id:
        return []
    entries = await redis.xrange(
        REALTIME_STREAM_KEY,
        min=f"({last_event_id}",
        max="+",
        count=limit,
    )
    replayed: list[dict[str, Any]] = []
    for stream_id, fields in entries:
        raw_payload = fields.get("payload")
        if not isinstance(raw_payload, str):
            continue
        envelope: dict[str, Any] = json.loads(raw_payload)
        envelope["id"] = stream_id
        if is_event_visible_to_user(envelope, user_id=user_id, role=role):
            replayed.append(envelope)
    return replayed
