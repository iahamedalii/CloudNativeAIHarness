"""Bounded-concurrency Orchestrator managing 4-5 concurrent coding agents."""

from __future__ import annotations

import asyncio
import uuid
from typing import Optional

from app.agent.llm import LLMClient
from app.agent.loop import AutonomousAgentLoop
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
)
from app.sandbox.base import SandboxDriver
from app.sandbox.docker_driver import DockerSandboxDriver
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus


class OrchestratorManager:
    def __init__(self, cfg: Settings, db: Database, event_bus: EventBus):
        self.cfg = cfg
        self.db = db
        self.event_bus = event_bus
        self.repo_cache = RepoCacheManager(
            cache_dir=cfg.cache_dir,
            workspace_root=cfg.workspace_root,
            sample_repo_path=cfg.sample_repo_path,
        )
        self.llm_client = LLMClient(cfg)
        self._semaphore = asyncio.Semaphore(cfg.max_concurrent_agents)
        self._tasks: dict[str, asyncio.Task[AgentRun]] = {}
        self._active_run_ids: set[str] = set()
        self._queued_run_ids: set[str] = set()
        self._driver: SandboxDriver = LocalSandboxDriver()

    async def initialize(self) -> None:
        """Select Docker sandbox driver when configured and reachable; otherwise fall back to local."""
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
            sandbox_driver=self._driver.name,
        )
        await self._persist_run(run)
        await self.event_bus.emit(
            run.id,
            EventType.RUN_STATUS,
            AgentPhase.QUEUED,
            {"status": RunStatus.QUEUED.value, "phase": AgentPhase.QUEUED.value},
        )

        self._queued_run_ids.add(run_id)
        task = asyncio.create_task(self._run_with_concurrency_limit(run), name=f"agent-{run_id}")
        self._tasks[run_id] = task
        task.add_done_callback(lambda _t, rid=run_id: self._tasks.pop(rid, None))
        return run

    async def submit_batch(self, tasks: list[TaskCreateRequest]) -> list[AgentRun]:
        runs: list[AgentRun] = []
        for req in tasks:
            runs.append(await self.submit_task(req))
        return runs

    async def _run_with_concurrency_limit(self, run: AgentRun) -> AgentRun:
        loop_runner = AutonomousAgentLoop(
            cfg=self.cfg,
            repo_cache=self.repo_cache,
            sandbox_driver=self._driver,
            llm_client=self.llm_client,
            event_bus=self.event_bus,
            persist_run=self._persist_run,
        )
        try:
            async with self._semaphore:
                self._queued_run_ids.discard(run.id)
                self._active_run_ids.add(run.id)
                try:
                    return await asyncio.wait_for(
                        loop_runner.execute(run),
                        timeout=self.cfg.agent_timeout_seconds,
                    )
                except asyncio.TimeoutError:
                    run.error = f"Agent timed out after {self.cfg.agent_timeout_seconds}s"
                    run.status = RunStatus.FAILED
                    run.phase = AgentPhase.FAILED
                    await self._persist_run(run)
                    return run
                finally:
                    self._active_run_ids.discard(run.id)
        finally:
            self._queued_run_ids.discard(run.id)

    async def cancel_run(self, run_id: str) -> bool:
        task = self._tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            return True
        return False

    async def wait_all(self) -> None:
        if self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def get_metrics(self) -> HarnessMetrics:
        runs = await asyncio.to_thread(self.db.list_runs, 500)
        completed = sum(1 for r in runs if r.status == RunStatus.COMPLETED)
        failed = sum(1 for r in runs if r.status in {RunStatus.FAILED, RunStatus.CANCELLED})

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

        return HarnessMetrics(
            max_concurrent_agents=self.cfg.max_concurrent_agents,
            active_agents=len(self._active_run_ids),
            queued_tasks=len(self._queued_run_ids),
            completed_runs=completed,
            failed_runs=failed,
            total_runs=len(runs),
            avg_startup_ms=avg_startup,
            under_5s_rate=under_5s,
            cache_hit_rate=cache_hit_rate,
            sandbox_driver=self._driver.name,
            llm_provider=self.cfg.llm_provider,
        )
