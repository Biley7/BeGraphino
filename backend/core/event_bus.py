"""Lightweight asyncio pub/sub with per-stream isolation and bounded replay.

Streams
-------
Events carry a ``session_id`` and an optional ``run_id``.

* ``subscribe(session_id)``           -> every event of that session (compiler + all runs).
* ``subscribe(session_id, run_id=X)`` -> only events published with ``run_id == X``.

Ordering / race safety
----------------------
Each session has one monotonically increasing ``seq``. ``publish`` (append to history +
fan-out) and ``subscribe`` (snapshot replay + register queue) run under the same
``asyncio.Lock`` and contain no ``await`` between snapshot and registration, so an event is
delivered exactly once: either via replay or via live fan-out, never both, never neither.

Overflow policy
---------------
Each subscriber queue is bounded. When full, the **oldest** queued event is dropped to make
room for the newest and ``Subscription.dropped`` is incremented. Publishers never block.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict, deque
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["BusEvent", "EventBus", "Subscription", "SubscriptionClosedError"]


class SubscriptionClosedError(Exception):
    """Raised by ``Subscription.get`` once the subscription has been closed."""


class BusEvent(BaseModel):
    """A typed event envelope. ``type`` names the payload kind (e.g. ``mcts.round``)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    seq: int
    type: str
    session_id: str
    run_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str


_CLOSED: Any = object()
_MAX_RUNS = 64  # retained per-run replay buffers per session (oldest dropped first)


class Subscription:
    """A subscriber's private bounded queue. Usable as ``async with`` and ``async for``."""

    def __init__(self, bus: EventBus, session_id: str, run_id: str | None, maxsize: int) -> None:
        self._bus = bus
        self.session_id = session_id
        self.run_id = run_id
        self._queue: asyncio.Queue[Any] = asyncio.Queue(maxsize=maxsize)
        self.dropped = 0
        self.closed = False

    def _matches(self, event: BusEvent) -> bool:
        return self.run_id is None or event.run_id == self.run_id

    def _offer(self, event: Any) -> None:
        """Non-blocking enqueue; drops the oldest item when full."""
        if self._queue.full():
            try:
                self._queue.get_nowait()
                self.dropped += 1
            except asyncio.QueueEmpty:  # pragma: no cover - defensive
                pass
        self._queue.put_nowait(event)

    async def get(self) -> BusEvent:
        if self.closed and self._queue.empty():
            raise SubscriptionClosedError
        item = await self._queue.get()
        if item is _CLOSED:
            self._queue.put_nowait(_CLOSED)  # keep waking any further getters
            raise SubscriptionClosedError
        return item  # type: ignore[no-any-return]

    def get_nowait(self) -> BusEvent:
        item = self._queue.get_nowait()
        if item is _CLOSED:
            self._queue.put_nowait(_CLOSED)
            raise SubscriptionClosedError
        return item  # type: ignore[no-any-return]

    def pending(self) -> int:
        return self._queue.qsize()

    async def close(self) -> None:
        await self._bus.unsubscribe(self)

    def __aiter__(self) -> AsyncIterator[BusEvent]:
        return self._iterate()

    async def _iterate(self) -> AsyncIterator[BusEvent]:
        try:
            while True:
                try:
                    yield await self.get()
                except SubscriptionClosedError:
                    return
        finally:
            self._bus._remove(self)  # also runs on cancellation / generator close

    async def __aenter__(self) -> Subscription:
        return self

    async def __aexit__(self, *exc: object) -> None:
        self._bus._remove(self)


class _SessionState:
    def __init__(self, history_size: int, run_history_size: int) -> None:
        self.seq = 0
        self.history: deque[BusEvent] = deque(maxlen=history_size)
        self.run_history: dict[str, deque[BusEvent]] = {}
        self.run_history_size = run_history_size
        self.subscribers: list[Subscription] = []


class EventBus:
    """In-process async event bus."""

    def __init__(
        self,
        *,
        history_size: int = 200,
        run_history_size: int = 200,
        queue_size: int = 256,
        max_sessions: int = 256,
    ) -> None:
        if min(history_size, run_history_size, queue_size, max_sessions) < 1:
            raise ValueError("bus sizes must be >= 1")
        self._history_size = history_size
        self._run_history_size = run_history_size
        self._queue_size = queue_size
        self._max_sessions = max_sessions
        self._sessions: OrderedDict[str, _SessionState] = OrderedDict()
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ internals
    def _state(self, session_id: str) -> _SessionState:
        state = self._sessions.get(session_id)
        if state is None:
            state = _SessionState(self._history_size, self._run_history_size)
            self._sessions[session_id] = state
        self._sessions.move_to_end(session_id)
        return state

    def _evict(self) -> None:
        """Drop least-recently-used sessions without live subscribers beyond the cap."""
        if len(self._sessions) <= self._max_sessions:
            return
        for sid in list(self._sessions):
            if len(self._sessions) <= self._max_sessions:
                break
            if not self._sessions[sid].subscribers:
                del self._sessions[sid]

    def _remove(self, sub: Subscription) -> None:
        """Synchronous, idempotent unsubscribe (safe from cancellation paths)."""
        if sub.closed:
            return
        sub.closed = True
        state = self._sessions.get(sub.session_id)
        if state is not None and sub in state.subscribers:
            state.subscribers.remove(sub)
            if not state.subscribers and state.seq == 0 and not state.history:
                del self._sessions[sub.session_id]
        sub._offer(_CLOSED)

    # ------------------------------------------------------------------ public API
    async def publish(
        self,
        session_id: str,
        type: str,  # noqa: A002 - mirrors the event field name
        data: dict[str, Any] | None = None,
        *,
        run_id: str | None = None,
    ) -> BusEvent:
        async with self._lock:
            state = self._state(session_id)
            state.seq += 1
            event = BusEvent(
                seq=state.seq,
                type=type,
                session_id=session_id,
                run_id=run_id,
                data=dict(data or {}),
                timestamp=datetime.now(UTC).isoformat(),
            )
            state.history.append(event)
            if run_id is not None:
                if run_id not in state.run_history and len(state.run_history) >= _MAX_RUNS:
                    state.run_history.pop(next(iter(state.run_history)))
                state.run_history.setdefault(run_id, deque(maxlen=state.run_history_size)).append(
                    event
                )
            for sub in list(state.subscribers):
                if sub.closed:
                    state.subscribers.remove(sub)
                elif sub._matches(event):
                    sub._offer(event)
            self._evict()
            return event

    async def subscribe(
        self,
        session_id: str,
        run_id: str | None = None,
        *,
        replay: int = 0,
        queue_size: int | None = None,
    ) -> Subscription:
        """Register a subscriber, pre-filled with up to ``replay`` most recent events."""
        if replay < 0:
            raise ValueError("replay must be >= 0")
        async with self._lock:
            state = self._state(session_id)
            sub = Subscription(self, session_id, run_id, queue_size or self._queue_size)
            if replay:
                source = state.history if run_id is None else state.run_history.get(run_id, ())
                backlog = list(source)[-min(replay, sub._queue.maxsize) :]
                for event in backlog:
                    sub._queue.put_nowait(event)
            state.subscribers.append(sub)
            return sub

    async def unsubscribe(self, sub: Subscription) -> None:
        async with self._lock:
            self._remove(sub)

    async def close_session(self, session_id: str) -> None:
        """Close all subscribers of a session and discard its history."""
        async with self._lock:
            state = self._sessions.pop(session_id, None)
            if state is None:
                return
            for sub in list(state.subscribers):
                sub.closed = True
                sub._offer(_CLOSED)
            state.subscribers.clear()

    # ------------------------------------------------------------------ introspection
    def subscriber_count(self, session_id: str) -> int:
        state = self._sessions.get(session_id)
        return 0 if state is None else len(state.subscribers)

    def session_count(self) -> int:
        return len(self._sessions)

    def history(self, session_id: str, run_id: str | None = None) -> list[BusEvent]:
        state = self._sessions.get(session_id)
        if state is None:
            return []
        if run_id is None:
            return list(state.history)
        return list(state.run_history.get(run_id, ()))
