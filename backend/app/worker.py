"""Standalone scalable Worker process (`python -m app.worker`).

Consumes queued run IDs from Redis (`TaskQueue`), atomically claims each run with an
execution lease in PostgreSQL, supports both standard 4-role runs and Planner Fan-Out
parent runs, renews leases via heartbeats, streams SSE via Redis Pub/Sub, and recovers stale leases.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from typing import Optional

from app.agent.fanout import FanoutCoordinator
from app.agent.llm import LLMClient
from app.agent.loop import AutonomousAgentLoop
from app.artifacts import ArtifactManager
from app.cache.repo_cache import RepoCacheManager
from app.config import Settings, settings
from app.db import Database
from app.models import AgentPhase, AgentRun, EventType, RunStatus, utc_now_iso
from app.queue import TaskQueue
from app.sandbox.base import SandboxDriver
from app.sandbox.docker_driver import DockerSandboxDriver
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("harness.worker")


class HarnessWorker:
    def __init__(
        self,
        cfg: Settings,
        db: Database,
        event_bus: EventBus,
        task_queue: TaskQueue,
        worker_id: Optional[str] = None,
    ):
        self.cfg = cfg
        self.db = db
        self.event_bus = event_bus
        self.task_queue = task_queue
        self.worker_id = worker_id or cfg.worker_id
        self.repo_cache = RepoCacheManager(
            cache_dir=cfg.cache_dir,
            workspace_root=cfg.workspace_root,
            sample_repo_path=cfg.sample_repo_path,
        )
        self.artifacts = ArtifactManager(cfg.db_path.parent / "artifacts")
        self.llm_client = LLMClient(cfg)
        self._driver: SandboxDriver = LocalSandboxDriver()
        self._semaphore = asyncio.Semaphore(cfg.worker_concurrency)
        self._active_tasks: dict[str, asyncio.Task[None]] = {}
        self._stop_event = asyncio.Event()

    async def initialize(self) -> None:
        if self.cfg.sandbox_driver == "docker" and await DockerSandboxDriver.is_available():
            self._driver = DockerSandboxDriver(self.cfg)
        else:
            self._driver = LocalSandboxDriver()
        logger.info(
            "Worker %s initialized | db=%s | queue=%s | driver=%s | concurrency=%d",
            self.worker_id,
            self.db.backend_name,
            self.task_queue.backend_name,
            self._driver.name,
            self.cfg.worker_concurrency,
        )

    async def _persist_run(self, run: AgentRun) -> None:
        await asyncio.to_thread(self.db.save_run, run)

    async def _enqueue_child_run(self, child: AgentRun) -> None:
        await self._persist_run(child)
        await self.event_bus.emit(
            child.id,
            EventType.RUN_STATUS,
            AgentPhase.QUEUED,
            {
                "status": RunStatus.QUEUED.value,
                "phase": AgentPhase.QUEUED.value,
                "parent_run_id": child.parent_run_id,
                "role_states": child.role_states,
            },
        )
        await self.task_queue.enqueue(child.id)

    async def _lease_heartbeat_loop(self, run_id: str, stop_hb: asyncio.Event, task: asyncio.Task[AgentRun]) -> None:
        interval = max(2, min(self.cfg.heartbeat_interval_seconds, self.cfg.lease_ttl_seconds // 3))
        while not stop_hb.is_set():
            try:
                await asyncio.wait_for(stop_hb.wait(), timeout=interval)
                break
            except asyncio.TimeoutError:
                await asyncio.to_thread(
                    self.db.renew_lease, run_id, self.worker_id, self.cfg.lease_ttl_seconds
                )
                if await self.task_queue.is_cancel_requested(run_id):
                    logger.info("Worker %s received cancel signal for run %s", self.worker_id, run_id)
                    await self.task_queue.clear_cancel(run_id)
                    task.cancel()
                    break

    async def process_run_id(self, run_id: str) -> Optional[AgentRun]:
        """Claim and execute a single queued run ID (standard or fan-out parent) with lease protection."""
        claimed = await asyncio.to_thread(
            self.db.claim_run, run_id, self.worker_id, self.cfg.lease_ttl_seconds
        )
        if claimed is None:
            logger.debug("Worker %s skipped run %s (already claimed or not queued)", self.worker_id, run_id)
            return None

        logger.info(
            "Worker %s claimed run %s (attempt %d, fanout=%s): %s",
            self.worker_id,
            claimed.id,
            claimed.attempt_count,
            claimed.is_fanout_parent,
            claimed.title,
        )

        if claimed.is_fanout_parent:
            coordinator = FanoutCoordinator(
                cfg=self.cfg,
                db=self.db,
                repo_cache=self.repo_cache,
                artifacts=self.artifacts,
                sandbox_driver=self._driver,
                llm_client=self.llm_client,
                event_bus=self.event_bus,
                persist_run=self._persist_run,
                enqueue_child=self._enqueue_child_run,
            )
            coro = coordinator.execute(claimed)
        else:
            loop_runner = AutonomousAgentLoop(
                cfg=self.cfg,
                db=self.db,
                repo_cache=self.repo_cache,
                artifacts=self.artifacts,
                sandbox_driver=self._driver,
                llm_client=self.llm_client,
                event_bus=self.event_bus,
                persist_run=self._persist_run,
            )
            coro = loop_runner.execute(claimed)

        stop_hb = asyncio.Event()
        exec_task = asyncio.create_task(coro, name=f"exec-{run_id}")
        hb_task = asyncio.create_task(
            self._lease_heartbeat_loop(run_id, stop_hb, exec_task),
            name=f"lease-{run_id}",
        )

        try:
            return await asyncio.wait_for(exec_task, timeout=self.cfg.agent_timeout_seconds)
        except asyncio.TimeoutError:
            exec_task.cancel()
            for k, v in list(claimed.role_states.items()):
                if v == "running":
                    claimed.role_states[k] = "failed"
            claimed.error = f"Agent timed out after {self.cfg.agent_timeout_seconds}s on {self.worker_id}"
            claimed.status = RunStatus.FAILED
            claimed.phase = AgentPhase.FAILED
            claimed.completed_at = utc_now_iso()
            await self._persist_run(claimed)
            await self.event_bus.emit(
                claimed.id,
                EventType.RUN_STATUS,
                AgentPhase.FAILED,
                {
                    "status": RunStatus.FAILED.value,
                    "phase": AgentPhase.FAILED.value,
                    "worker_id": self.worker_id,
                    "role_states": claimed.role_states,
                    "error": claimed.error,
                },
            )
            return claimed
        except asyncio.CancelledError:
            return claimed
        finally:
            stop_hb.set()
            hb_task.cancel()
            await asyncio.gather(hb_task, return_exceptions=True)
            await asyncio.to_thread(self.db.release_lease, run_id)

    async def _worker_heartbeat_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.task_queue.register_worker_heartbeat(
                    worker_id=self.worker_id,
                    active_runs=len(self._active_tasks),
                    concurrency=self.cfg.worker_concurrency,
                    sandbox_driver=self._driver.name,
                    ttl_seconds=max(25, self.cfg.heartbeat_interval_seconds * 3),
                )
            except Exception as exc:
                logger.warning("Worker %s heartbeat error: %s", self.worker_id, exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.cfg.heartbeat_interval_seconds)
            except asyncio.TimeoutError:
                pass

    async def _stale_lease_reaper_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                requeued = await asyncio.to_thread(self.db.reclaim_stale_runs, 2)
                for rid in requeued:
                    logger.warning("Worker %s recovered stale lease for run %s; re-enqueueing", self.worker_id, rid)
                    await self.event_bus.emit(
                        rid,
                        EventType.TRACE,
                        AgentPhase.QUEUED,
                        {
                            "step": "Crash Recovery — Stale Lease Reclaimed",
                            "detail": f"Detected expired worker lease; re-queued by {self.worker_id}.",
                            "duration_ms": 0,
                            "ok": True,
                        },
                    )
                    await self.task_queue.enqueue(rid)
            except Exception as exc:
                logger.warning("Worker %s lease reaper error: %s", self.worker_id, exc)
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=15.0)
            except asyncio.TimeoutError:
                pass

    async def _run_guarded(self, run_id: str) -> None:
        try:
            await self.process_run_id(run_id)
        finally:
            self._semaphore.release()
            self._active_tasks.pop(run_id, None)

    async def run_forever(self) -> None:
        await self.initialize()
        hb_task = asyncio.create_task(self._worker_heartbeat_loop(), name="worker-heartbeat")
        reaper_task = asyncio.create_task(self._stale_lease_reaper_loop(), name="lease-reaper")

        try:
            while not self._stop_event.is_set():
                await self._semaphore.acquire()
                if self._stop_event.is_set():
                    self._semaphore.release()
                    break

                run_id = await self.task_queue.dequeue(timeout=2)
                if not run_id:
                    self._semaphore.release()
                    continue

                task = asyncio.create_task(self._run_guarded(run_id), name=f"worker-run-{run_id}")
                self._active_tasks[run_id] = task
        finally:
            self._stop_event.set()
            hb_task.cancel()
            reaper_task.cancel()
            if self._active_tasks:
                logger.info("Worker %s waiting for %d active run(s) to finish...", self.worker_id, len(self._active_tasks))
                await asyncio.gather(*list(self._active_tasks.values()), return_exceptions=True)
            await asyncio.gather(hb_task, reaper_task, return_exceptions=True)
            await self.event_bus.close()
            await self.task_queue.close()
            logger.info("Worker %s shut down cleanly.", self.worker_id)

    def request_stop(self) -> None:
        self._stop_event.set()


async def _main() -> None:
    db = Database(settings.db_path, database_url=settings.database_url)
    event_bus = EventBus(db, redis_url=settings.redis_url)
    task_queue = TaskQueue(redis_url=settings.redis_url)
    worker = HarnessWorker(settings, db, event_bus, task_queue)

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, worker.request_stop)
        except NotImplementedError:
            pass

    await worker.run_forever()


if __name__ == "__main__":
    asyncio.run(_main())
