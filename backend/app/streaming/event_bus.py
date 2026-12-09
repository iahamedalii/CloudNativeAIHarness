"""Async pub/sub event bus powering live Server-Sent Events (SSE) streams across processes.

Uses Redis Pub/Sub when REDIS_URL is configured so separate Worker containers stream live
events through the stateless FastAPI gateway; falls back to in-memory queues in inline/test mode.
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
    def __init__(self, db: Database, redis_url: str = ""):
        self.db = db
        self.redis_url = redis_url.strip()
        self._use_redis = bool(self.redis_url)
        self._redis_pub: Any = None
        self._run_subscribers: dict[str, set[asyncio.Queue[StreamEvent]]] = defaultdict(set)
        self._global_subscribers: set[asyncio.Queue[StreamEvent]] = set()

        if self._use_redis:
            import redis.asyncio as aioredis  # type: ignore[import-not-found]

            self._redis_pub = aioredis.from_url(self.redis_url, decode_responses=True)

    @staticmethod
    def _channel_for_run(run_id: Optional[str]) -> str:
        return f"harness:events:{run_id}" if run_id is not None else "harness:events:global"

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

        if self._use_redis and self._redis_pub is not None:
            encoded = json.dumps(event.to_dict())
            await self._redis_pub.publish(self._channel_for_run(run_id), encoded)
            await self._redis_pub.publish(self._channel_for_run(None), encoded)
            return event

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
        if self._use_redis:
            async for frame in self._subscribe_redis(run_id=run_id, replay_history=replay_history):
                yield frame
            return

        queue: asyncio.Queue[StreamEvent] = asyncio.Queue(maxsize=500)
        seen_ids: set[str] = set()

        if run_id is not None:
            self._run_subscribers[run_id].add(queue)
        else:
            self._global_subscribers.add(queue)

        try:
            if run_id is not None and replay_history:
                history = await asyncio.to_thread(self.db.list_events, run_id)
                for ev in history:
                    seen_ids.add(ev.id)
                    yield self.format_sse(ev)

            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                    if ev.id not in seen_ids:
                        seen_ids.add(ev.id)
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

    async def _subscribe_redis(
        self,
        run_id: Optional[str],
        replay_history: bool,
    ) -> AsyncIterator[str]:
        import redis.asyncio as aioredis  # type: ignore[import-not-found]

        sub_client = aioredis.from_url(self.redis_url, decode_responses=True)
        pubsub = sub_client.pubsub()
        channel = self._channel_for_run(run_id)
        seen_ids: set[str] = set()

        await pubsub.subscribe(channel)
        try:
            if run_id is not None and replay_history:
                history = await asyncio.to_thread(self.db.list_events, run_id)
                for ev in history:
                    seen_ids.add(ev.id)
                    yield self.format_sse(ev)

            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15.0)
                if msg is None:
                    yield ": heartbeat\n\n"
                    continue
                raw_data = msg.get("data")
                if not isinstance(raw_data, str):
                    continue
                try:
                    parsed = json.loads(raw_data)
                    ev = StreamEvent(
                        id=parsed["id"],
                        run_id=parsed["run_id"],
                        type=EventType(parsed["type"]),
                        phase=AgentPhase(parsed["phase"]),
                        timestamp=parsed["timestamp"],
                        payload=parsed.get("payload", {}),
                    )
                except Exception:
                    continue
                if ev.id not in seen_ids:
                    seen_ids.add(ev.id)
                    yield self.format_sse(ev)
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
            await sub_client.aclose()

    async def close(self) -> None:
        if self._redis_pub is not None:
            await self._redis_pub.aclose()

    @staticmethod
    def format_sse(event: StreamEvent) -> str:
        data = json.dumps(event.to_dict())
        return f"id: {event.id}\nevent: {event.type.value}\ndata: {data}\n\n"
