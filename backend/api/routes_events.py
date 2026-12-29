"""Server-Sent Events stream over the in-process :class:`EventBus`.

``GET /api/events/{session_id}`` subscribes to one session (compile session id, run id, or
``sandbox`` for chaos/deploy events), optionally filtered to one ``run_id``. Up to ``replay``
recent events are delivered first, then live events. The subscriber queue is the bus's bounded
queue (oldest events are dropped on overflow), so a slow client cannot grow memory without
bound. Keepalive pings are sent by ``sse-starlette``; disconnects and cancellation always
unsubscribe. ``max_events`` optionally ends the stream after N events (bounded clients/tests).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from sse_starlette.sse import EventSourceResponse

from ..core.event_bus import EventBus, SubscriptionClosedError
from .deps import AppState, get_state

__all__ = ["event_stream", "router"]

router = APIRouter(tags=["events"])
_POLL_SECONDS = 0.5


async def event_stream(
    bus: EventBus,
    session_id: str,
    *,
    run_id: str | None = None,
    replay: int = 50,
    max_events: int | None = None,
    is_disconnected: Any = None,
) -> AsyncIterator[dict[str, str]]:
    """Yield SSE-ready dicts for one session; always unsubscribes on exit."""
    subscription = await bus.subscribe(session_id, run_id=run_id, replay=replay)
    sent = 0
    try:
        while max_events is None or sent < max_events:
            if is_disconnected is not None and await is_disconnected():
                return
            try:
                event = await asyncio.wait_for(subscription.get(), timeout=_POLL_SECONDS)
            except TimeoutError:
                continue
            except SubscriptionClosedError:
                return
            sent += 1
            yield {"event": event.type, "id": str(event.seq), "data": event.model_dump_json()}
    finally:
        await subscription.close()


@router.get(
    "/api/events/{session_id}",
    summary="Server-Sent Events stream of typed compiler and runtime events",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "SSE event stream"}},
)
async def events(
    session_id: str,
    request: Request,
    state: Annotated[AppState, Depends(get_state)],
    run_id: Annotated[str | None, Query(description="Only events of this run")] = None,
    replay: Annotated[int, Query(ge=0, le=200, description="Recent events to replay")] = 50,
    max_events: Annotated[
        int | None, Query(ge=1, le=10_000, description="Close after this many events")
    ] = None,
) -> EventSourceResponse:
    stream = event_stream(
        state.bus,
        session_id,
        run_id=run_id,
        replay=replay,
        max_events=max_events,
        is_disconnected=request.is_disconnected,
    )
    return EventSourceResponse(stream, ping=15)
