"""Distributed Task Queue & Worker Heartbeat Registry (Redis + In-Memory fallback)."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Optional

from app.models import WorkerInfo, utc_now_iso


QUEUE_KEY = "harness:queue:runs"
WORKER_KEY_PREFIX = "harness:workers:"
CANCEL_KEY_PREFIX = "harness:cancel:"


class TaskQueue:
    """Dispatches run IDs to scalable worker containers via Redis or in-memory queue."""

    def __init__(self, redis_url: str = ""):
        self.redis_url = redis_url.strip()
        self._use_redis = bool(self.redis_url)
        self._redis: Any = None
        self._mem_queue: asyncio.Queue[str] = asyncio.Queue()
        self._mem_workers: dict[str, WorkerInfo] = {}
        self._mem_cancels: set[str] = set()

        if self._use_redis:
            import redis.asyncio as aioredis  # type: ignore[import-not-found]

            self._redis = aioredis.from_url(self.redis_url, decode_responses=True)

    @property
    def backend_name(self) -> str:
        return "redis" if self._use_redis else "memory"

    async def enqueue(self, run_id: str) -> None:
        if self._use_redis:
            await self._redis.lpush(QUEUE_KEY, run_id)
        else:
            await self._mem_queue.put(run_id)

    async def dequeue(self, timeout: int = 2) -> Optional[str]:
        if self._use_redis:
            item = await self._redis.brpop(QUEUE_KEY, timeout=timeout)
            return item[1] if item else None
        try:
            return await asyncio.wait_for(self._mem_queue.get(), timeout=timeout)
        except asyncio.TimeoutError:
            return None

    async def register_worker_heartbeat(
        self,
        worker_id: str,
        active_runs: int,
        concurrency: int,
        sandbox_driver: str,
        ttl_seconds: int = 30,
    ) -> None:
        info = WorkerInfo(
            worker_id=worker_id,
            active_runs=active_runs,
            concurrency=concurrency,
            sandbox_driver=sandbox_driver,
            last_seen=utc_now_iso(),
        )
        if self._use_redis:
            data = info.model_dump() if hasattr(info, "model_dump") else info.dict()
            await self._redis.setex(f"{WORKER_KEY_PREFIX}{worker_id}", ttl_seconds, json.dumps(data))
        else:
            self._mem_workers[worker_id] = info

    async def list_active_workers(self) -> list[WorkerInfo]:
        if self._use_redis:
            workers: list[WorkerInfo] = []
            async for key in self._redis.scan_iter(match=f"{WORKER_KEY_PREFIX}*"):
                raw = await self._redis.get(key)
                if raw:
                    try:
                        workers.append(WorkerInfo(**json.loads(raw)))
                    except Exception:
                        pass
            workers.sort(key=lambda w: w.worker_id)
            return workers
        return sorted(self._mem_workers.values(), key=lambda w: w.worker_id)

    async def request_cancel(self, run_id: str) -> None:
        if self._use_redis:
            await self._redis.setex(f"{CANCEL_KEY_PREFIX}{run_id}", 300, "1")
        else:
            self._mem_cancels.add(run_id)

    async def is_cancel_requested(self, run_id: str) -> bool:
        if self._use_redis:
            val = await self._redis.get(f"{CANCEL_KEY_PREFIX}{run_id}")
            return val == "1"
        return run_id in self._mem_cancels

    async def clear_cancel(self, run_id: str) -> None:
        if self._use_redis:
            await self._redis.delete(f"{CANCEL_KEY_PREFIX}{run_id}")
        else:
            self._mem_cancels.discard(run_id)

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
