"""In-process event bus powering Server-Sent Event streams (activity feed, Forge, disruptions).

Publishers call ``event_bus.publish(channel, type, payload)`` from sync or async code; SSE
endpoints subscribe with ``async for evt in event_bus.subscribe(channel)``. A bounded ring
buffer per channel lets a reconnecting client replay recent history.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from collections import deque
from collections.abc import AsyncIterator
from typing import Any


class Event(dict):
    @property
    def sse(self) -> str:
        return f"id: {self['id']}\nevent: {self['type']}\ndata: {json.dumps(self)}\n\n"


class EventBus:
    def __init__(self, history: int = 200):
        self._subs: dict[str, set[asyncio.Queue]] = {}
        self._history: dict[str, deque[Event]] = {}
        self._history_len = history
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def publish(self, channel: str, type_: str, payload: dict[str, Any] | None = None, **extra: Any) -> Event:
        evt = Event(
            id=f"evt_{uuid.uuid4().hex[:10]}",
            channel=channel,
            type=type_,
            ts=time.time(),
            payload=payload or {},
            **extra,
        )
        with self._lock:
            self._history.setdefault(channel, deque(maxlen=self._history_len)).append(evt)
            self._history.setdefault("*", deque(maxlen=self._history_len)).append(evt)
            targets = list(self._subs.get(channel, set()) | self._subs.get("*", set()))
        for q in targets:
            loop = self._loop
            if loop is not None and loop.is_running():
                try:
                    loop.call_soon_threadsafe(q.put_nowait, evt)
                except RuntimeError:
                    pass
            else:
                try:
                    q.put_nowait(evt)
                except Exception:
                    pass
        return evt

    def history(self, channel: str, limit: int = 50) -> list[Event]:
        with self._lock:
            return list(self._history.get(channel, deque()))[-limit:]

    async def subscribe(self, channel: str, replay: int = 0, heartbeat: float = 15.0) -> AsyncIterator[Event]:
        q: asyncio.Queue = asyncio.Queue()
        with self._lock:
            self._subs.setdefault(channel, set()).add(q)
        try:
            # flush headers immediately so EventSource.onopen fires
            yield Event(id="hello", channel=channel, type="heartbeat", ts=time.time(), payload={})
            if replay:
                for evt in self.history(channel, replay):
                    yield evt
            while True:
                try:
                    evt = await asyncio.wait_for(q.get(), timeout=heartbeat)
                    yield evt
                except TimeoutError:
                    yield Event(id="hb", channel=channel, type="heartbeat", ts=time.time(), payload={})
        finally:
            with self._lock:
                self._subs.get(channel, set()).discard(q)


event_bus = EventBus()
