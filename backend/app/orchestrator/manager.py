"""Orchestrator managing task submission, Planner Fan-Out, distributed Redis dispatch or inline execution, artifacts, and approval gates."""

from __future__ import annotations

import asyncio
import uuid
from typing import Optional

from app.agent.fanout import FanoutCoordinator
from app.agent.llm import LLMClient
from app.agent.loop import AutonomousAgentLoop
from app.artifacts import ArtifactManager
from app.cache.repo_cache import RepoCacheManager
from app.config import Settings
from app.db import Database
from app.models import (
    AgentPhase,
    AgentRun,
    EventType,
    HarnessMetrics,
    RunStatus,
    TaskCreateRequest,
    WorkerInfo,
    utc_now_iso,
)
from app.queue import TaskQueue
from app.sandbox.base import SandboxDriver
from app.sandbox.docker_driver import DockerSandboxDriver
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus


class OrchestratorManager:
    def __init__(
        self,
        cfg: Settings,
        db: Database,
        event_bus: EventBus,
        task_queue: Optional[TaskQueue] = None,
    ):
        self.cfg = cfg
        self.db = db
        self.event_bus = event_bus
        self.task_queue = task_queue or TaskQueue(redis_url=cfg.redis_url)
        self.repo_cache = RepoCacheManager(
            cache_dir=cfg.cache_dir,
            workspace_root=cfg.workspace_root,
            sample_repo_path=cfg.sample_repo_path,
        )
        self.artifacts = ArtifactManager(cfg.db_path.parent / "artifacts")
        self.llm_client = LLMClient(cfg)
        self._semaphore = asyncio.Semaphore(cfg.max_concurrent_agents)
        self._tasks: dict[str, asyncio.Task[AgentRun]] = {}
        self._active_run_ids: set[str] = set()
        self._queued_run_ids: set[str] = set()
        self._driver: SandboxDriver = LocalSandboxDriver()

    async def initialize(self) -> None:
        if self.cfg.sandbox_driver == "docker" and await DockerSandboxDriver.is_available():
            self._driver = DockerSandboxDriver(self.cfg)
        else:
            self._driver = LocalSandboxDriver()

    @property
    def active_driver_name(self) -> str:
        return self._driver.name

    async def _persist_run(self, run: AgentRun) -> None:
        await asyncio.to_thread(self.db.save_run, run)

    async def submit_task(self, req: TaskCreateRequest) -> AgentRun:
        run_id = uuid.uuid4().hex[:10]
        run = AgentRun(
            id=run_id,
            title=req.title,
            repo_url=req.repo_url,
            prompt=req.prompt,
            test_command=req.test_command,
            branch=req.branch,
            status=RunStatus.QUEUED,
            phase=AgentPhase.QUEUED,
            max_iterations=req.max_iterations or self.cfg.max_agent_iterations,
            require_approval=req.require_approval,
            is_fanout_parent=req.fanout,
            max_subtasks=min(3, max(2, req.max_subtasks)),
            sandbox_driver=self._driver.name,
        )
        await self._persist_run(run)
        await self.event_bus.emit(
            run.id,
            EventType.RUN_STATUS,
            AgentPhase.QUEUED,
            {
                "status": RunStatus.QUEUED.value,
                "phase": AgentPhase.QUEUED.value,
                "is_fanout_parent": run.is_fanout_parent,
                "role_states": run.role_states,
            },
        )

        if self.cfg.execution_mode == "worker":
            await self.task_queue.enqueue(run_id)
            return run

        self._spawn_inline_task(run)
        return run

    def _spawn_inline_task(self, run: AgentRun) -> None:
        self._queued_run_ids.add(run.id)
        task = asyncio.create_task(self._run_with_concurrency_limit(run), name=f"agent-{run.id}")
        self._tasks[run.id] = task
        task.add_done_callback(lambda _t, rid=run.id: self._tasks.pop(rid, None))

    async def _enqueue_inline_child(self, child: AgentRun) -> None:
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
        self._spawn_inline_task(child)

    async def submit_batch(self, tasks: list[TaskCreateRequest]) -> list[AgentRun]:
        runs: list[AgentRun] = []
        for req in tasks:
            runs.append(await self.submit_task(req))
        return runs

    async def _run_with_concurrency_limit(self, run: AgentRun) -> AgentRun:
        if run.is_fanout_parent:
            coordinator = FanoutCoordinator(
                cfg=self.cfg,
                db=self.db,
                repo_cache=self.repo_cache,
                artifacts=self.artifacts,
                sandbox_driver=self._driver,
                llm_client=self.llm_client,
                event_bus=self.event_bus,
                persist_run=self._persist_run,
                enqueue_child=self._enqueue_inline_child,
            )
            self._queued_run_ids.discard(run.id)
            self._active_run_ids.add(run.id)
            run.worker_id = "inline-coordinator"
            try:
                return await asyncio.wait_for(
                    coordinator.execute(run),
                    timeout=self.cfg.agent_timeout_seconds,
                )
            finally:
                self._active_run_ids.discard(run.id)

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
        try:
            async with self._semaphore:
                self._queued_run_ids.discard(run.id)
                self._active_run_ids.add(run.id)
                run.worker_id = "inline-orchestrator"
                try:
                    return await asyncio.wait_for(
                        loop_runner.execute(run),
                        timeout=self.cfg.agent_timeout_seconds,
                    )
                except asyncio.TimeoutError:
                    for k, v in list(run.role_states.items()):
                        if v == "running":
                            run.role_states[k] = "failed"
                    run.error = f"Agent timed out after {self.cfg.agent_timeout_seconds}s"
                    run.status = RunStatus.FAILED
                    run.phase = AgentPhase.FAILED
                    await self._persist_run(run)
                    return run
                finally:
                    self._active_run_ids.discard(run.id)
        finally:
            self._queued_run_ids.discard(run.id)

    async def approve_run(self, run_id: str) -> Optional[AgentRun]:
        run = await asyncio.to_thread(self.db.get_run, run_id)
        if not run or run.status != RunStatus.AWAITING_APPROVAL:
            return None
        run.status = RunStatus.COMPLETED
        run.phase = AgentPhase.DONE
        run.completed_at = utc_now_iso()
        await self._persist_run(run)
        audits = await asyncio.to_thread(self.db.list_tool_audits, run.id)
        await asyncio.to_thread(self.artifacts.save_execution_report, run, audits)
        await self.event_bus.emit(
            run.id,
            EventType.TRACE,
            AgentPhase.DONE,
            {
                "step": "User Approval Gate — Approved",
                "detail": "Patch approved by user and marked ready for delivery.",
                "duration_ms": 0,
                "ok": True,
            },
        )
        await self.event_bus.emit(
            run.id,
            EventType.RUN_STATUS,
            AgentPhase.DONE,
            {"status": run.status.value, "phase": run.phase.value, "role_states": run.role_states},
        )
        return run

    async def reject_run(self, run_id: str, reason: str) -> Optional[AgentRun]:
        run = await asyncio.to_thread(self.db.get_run, run_id)
        if not run or run.status != RunStatus.AWAITING_APPROVAL:
            return None
        run.status = RunStatus.REJECTED
        run.phase = AgentPhase.REJECTED
        run.error = reason
        run.completed_at = utc_now_iso()
        await self._persist_run(run)
        audits = await asyncio.to_thread(self.db.list_tool_audits, run.id)
        await asyncio.to_thread(self.artifacts.save_execution_report, run, audits)
        await self.event_bus.emit(
            run.id,
            EventType.TRACE,
            AgentPhase.REJECTED,
            {
                "step": "User Approval Gate — Rejected",
                "detail": reason,
                "duration_ms": 0,
                "ok": False,
            },
        )
        await self.event_bus.emit(
            run.id,
            EventType.RUN_STATUS,
            AgentPhase.REJECTED,
            {
                "status": run.status.value,
                "phase": run.phase.value,
                "role_states": run.role_states,
                "error": reason,
            },
        )
        return run

    async def clear_history(self) -> int:
        deleted_ids = await asyncio.to_thread(self.db.clear_finished_runs)
        if deleted_ids:
            await asyncio.to_thread(self.artifacts.delete_artifacts, deleted_ids)
        return len(deleted_ids)

    async def cancel_run(self, run_id: str) -> bool:
        if self.cfg.execution_mode == "worker":
            await self.task_queue.request_cancel(run_id)
            return True
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            return True
        return False

    async def list_workers(self) -> list[WorkerInfo]:
        return await self.task_queue.list_active_workers()

    async def wait_all(self) -> None:
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def get_metrics(self) -> HarnessMetrics:
        runs = await asyncio.to_thread(self.db.list_runs, 500)
        db_active, db_queued = await asyncio.to_thread(self.db.count_active_and_queued)
        workers = await self.task_queue.list_active_workers()

        awaiting = sum(1 for r in runs if r.status == RunStatus.AWAITING_APPROVAL)
        completed = sum(1 for r in runs if r.status == RunStatus.COMPLETED)
        failed = sum(
            1 for r in runs if r.status in {RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.REJECTED}
        )

        startups = [r.startup_ms for r in runs if r.startup_ms is not None]
        avg_startup = round(sum(startups) / len(startups), 1) if startups else 0.0
        under_5s = (
            round(100.0 * sum(1 for s in startups if s < 5000.0) / len(startups), 1)
            if startups
            else 100.0
        )

        cache_samples = [r.cache_hit for r in runs if r.cache_hit is not None]
        cache_hit_rate = (
            round(100.0 * sum(1 for c in cache_samples if c) / len(cache_samples), 1)
            if cache_samples
            else 0.0
        )

        if self.cfg.execution_mode == "worker":
            active_agents = db_active
            queued_tasks = db_queued
            effective_capacity = (
                min(self.cfg.max_concurrent_agents, sum(w.concurrency for w in workers))
                if workers
                else self.cfg.max_concurrent_agents
            )
        else:
            active_agents = len(self._active_run_ids)
            queued_tasks = len(self._queued_run_ids)
            effective_capacity = self.cfg.max_concurrent_agents

        return HarnessMetrics(
            max_concurrent_agents=effective_capacity,
            active_agents=active_agents,
            queued_tasks=queued_tasks,
            awaiting_approval_runs=awaiting,
            completed_runs=completed,
            failed_runs=failed,
            total_runs=len(runs),
            avg_startup_ms=avg_startup,
            under_5s_rate=under_5s,
            cache_hit_rate=cache_hit_rate,
            sandbox_driver=self._driver.name,
            llm_provider=self.cfg.llm_provider,
            active_workers=len(workers),
            worker_ids=[w.worker_id for w in workers],
            database_backend=self.db.backend_name,
            queue_backend=self.task_queue.backend_name,
            execution_mode=self.cfg.execution_mode,
        )
