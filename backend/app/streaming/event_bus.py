"""Async pub/sub event bus powering live Server-Sent Events (SSE) streams.

Note on scaling to 100+ agents across multiple worker nodes:
Swap `_subscribers` for a Redis Pub/Sub or NATS JetStream backend while keeping
the exact same `publish()` and `subscribe()` interface.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections import defaultdict
from typing import Any, AsyncIterator, Optional

from app.db import Database
from app.models import AgentPhase, EventType, StreamEvent


class EventBus:
    def __init__(self, db: Database):
        self.db = db
        self._run_subscribers: dict[str, set[asyncio.Queue[StreamEvent]]] = defaultdict(set)
        self._global_subscribers: set[asyncio.Queue[StreamEvent]] = set()

    async def emit(
        self,
        run_id: str,
        event_type: EventType,
        phase: AgentPhase,
        payload: dict[str, Any],
    ) -> StreamEvent:
        event = StreamEvent(
            id=uuid.uuid4().hex[:12],
            run_id=run_id,
            type=event_type,
            phase=phase,
            payload=payload,
        )
        await asyncio.to_thread(self.db.save_event, event)

        for queue in list(self._run_subscribers.get(run_id, ())):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        for queue in list(self._global_subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass

        return event

    async def subscribe(
        self,
        run_id: Optional[str] = None,
        replay_history: bool = True,
    ) -> AsyncIterator[str]:
        """Yield SSE-formatted event frames (`event: ...\ndata: ...\n\n`)."""
        queue: asyncio.Queue[StreamEvent] = asyncio.Queue(maxsize=500)

        if run_id is not None:
            self._run_subscribers[run_id].add(queue)
        else:
            self._global_subscribers.add(queue)

        try:
            if run_id is not None and replay_history:
                history = await asyncio.to_thread(self.db.list_events, run_id)
                for ev in history:
                    yield self.format_sse(ev)

            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield self.format_sse(ev)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
        finally:
            if run_id is not None:
                self._run_subscribers[run_id].discard(queue)
                if not self._run_subscribers[run_id]:
                    self._run_subscribers.pop(run_id, None)
            else:
                self._global_subscribers.discard(queue)

    @staticmethod
    def format_sse(event: StreamEvent) -> str:
        data = json.dumps(event.to_dict())
        return f"id: {event.id}\nevent: {event.type.value}\ndata: {data}\n\n"
