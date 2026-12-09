"""Autonomous multi-role execution loop with artifact bundle generation.

Lifecycle:
  PROVISIONING -> ANALYZING (RepositoryAnalystAgent)
               -> PLANNING / CODING (CodingAgent)
               -> TESTING (TestingAgent) -> [SELF_HEALING retry if failed]
               -> REVIEWING (ReviewAgent)
               -> ARTIFACT BUNDLE (patch + modified-project.zip + execution-report.json)
               -> AWAITING_APPROVAL (Human-in-the-loop gate) -> DONE
"""

from __future__ import annotations

import asyncio
import time
from typing import Awaitable, Callable

from app.agent.llm import LLMClient
from app.agent.roles import (
    CodingAgent,
    RepositoryAnalystAgent,
    ReviewAgent,
    TestingAgent,
)
from app.agent.tools import ToolRegistry
from app.artifacts import ArtifactManager
from app.cache.repo_cache import RepoCacheManager
from app.config import Settings
from app.db import Database
from app.models import AgentPhase, AgentRun, EventType, RunStatus, utc_now_iso
from app.sandbox.base import SandboxDriver
from app.streaming.event_bus import EventBus

PersistRunFn = Callable[[AgentRun], Awaitable[None]]


class AutonomousAgentLoop:
    def __init__(
        self,
        cfg: Settings,
        db: Database,
        repo_cache: RepoCacheManager,
        artifacts: ArtifactManager,
        sandbox_driver: SandboxDriver,
        llm_client: LLMClient,
        event_bus: EventBus,
        persist_run: PersistRunFn,
    ):
        self.cfg = cfg
        self.db = db
        self.repo_cache = repo_cache
        self.artifacts = artifacts
        self.sandbox_driver = sandbox_driver
        self.llm_client = llm_client
        self.event_bus = event_bus
        self.persist_run = persist_run
        self.analyst = RepositoryAnalystAgent()
        self.coder = CodingAgent(llm_client)
        self.tester = TestingAgent()
        self.reviewer = ReviewAgent(llm_client)

    async def _set_phase(
        self,
        run: AgentRun,
        phase: AgentPhase,
        status: RunStatus | None = None,
        role_updates: dict[str, str] | None = None,
    ) -> None:
        run.phase = phase
        if status is not None:
            run.status = status
        if role_updates:
            run.role_states.update(role_updates)
        await self.persist_run(run)
        await self.event_bus.emit(
            run.id,
            EventType.RUN_STATUS,
            phase,
            {
                "status": run.status.value,
                "phase": run.phase.value,
                "iteration": run.iteration,
                "startup_ms": run.startup_ms,
                "cache_hit": run.cache_hit,
                "tests_passed": run.tests_passed,
                "files_changed": run.files_changed,
                "lines_added": run.lines_added,
                "lines_removed": run.lines_removed,
                "review_status": run.review_status,
                "role_states": run.role_states,
                "error": run.error,
            },
        )

    async def execute(self, run: AgentRun) -> AgentRun:
        workspace_path = None
        sandbox_handle = None
        run.started_at = utc_now_iso()

        try:
            # 1. PROVISIONING: Bare-mirror repo checkout + isolated sandbox boot
            await self._set_phase(run, AgentPhase.PROVISIONING, RunStatus.RUNNING)
            t0 = time.perf_counter()

            prepared = await self.repo_cache.prepare_workspace(run.id, run.repo_url, run.branch)
            workspace_path = prepared.workspace_path

            sandbox_handle = await self.sandbox_driver.start(run.id, workspace_path)
            total_startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)

            run.sandbox_driver = sandbox_handle.driver
            run.sandbox_id = sandbox_handle.sandbox_id
            run.cache_hit = prepared.cache_hit
            run.startup_ms = total_startup_ms
            await self.persist_run(run)

            await self.event_bus.emit(
                run.id,
                EventType.STARTUP_METRICS,
                AgentPhase.PROVISIONING,
                {
                    "driver": sandbox_handle.driver,
                    "sandbox_id": sandbox_handle.sandbox_id,
                    "cache_hit": prepared.cache_hit,
                    "base_commit": prepared.base_commit,
                    "repo_prepare_ms": prepared.prepare_ms,
                    "sandbox_boot_ms": sandbox_handle.boot_ms,
                    "total_startup_ms": total_startup_ms,
                },
            )
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.PROVISIONING,
                {
                    "step": "Provision isolated sandbox",
                    "detail": (
                        f"Driver={sandbox_handle.driver} ({sandbox_handle.sandbox_id}) | "
                        f"Cache={'HIT' if prepared.cache_hit else 'MISS'} | "
                        f"Startup={total_startup_ms:.0f}ms"
                    ),
                    "duration_ms": total_startup_ms,
                    "ok": True,
                },
            )

            tools = ToolRegistry(
                run_id=run.id,
                driver=self.sandbox_driver,
                handle=sandbox_handle,
                db=self.db,
                event_bus=self.event_bus,
                get_phase=lambda: run.phase,
            )

            async def _stream_terminal(stream_name: str, chunk: str) -> None:
                await self.event_bus.emit(
                    run.id,
                    EventType.TERMINAL,
                    run.phase,
                    {"stream": stream_name, "chunk": chunk},
                )

            # 2. REPOSITORY ANALYST AGENT (Read-Only)
            await self._set_phase(
                run,
                AgentPhase.ANALYZING,
                role_updates={"REPOSITORY_ANALYST": "running"},
            )
            t_analyze = time.perf_counter()
            repo_ctx = await self.analyst.analyze(tools, run.prompt)

            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.ANALYZING,
                {
                    "step": "Repository Analyst Agent",
                    "detail": repo_ctx.summary,
                    "duration_ms": round((time.perf_counter() - t_analyze) * 1000.0, 2),
                    "ok": True,
                },
            )
            await self.event_bus.emit(
                run.id,
                EventType.REASONING,
                AgentPhase.ANALYZING,
                {
                    "title": "Repository Analyst — Context Built",
                    "content": repo_ctx.summary,
                },
            )

            await self.event_bus.emit(
                run.id,
                EventType.TERMINAL,
                AgentPhase.ANALYZING,
                {"stream": "cmd", "chunk": f"$ {run.test_command}\n"},
            )
            baseline = await self.tester.execute_tests(tools, run.test_command, on_output=_stream_terminal)
            last_test_output = f"EXIT_CODE={baseline.exit_code}\n{baseline.stdout}\n{baseline.stderr}"

            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.ANALYZING,
                {
                    "step": "Testing Agent — Baseline verification",
                    "detail": f"Exit code {baseline.exit_code} in {baseline.duration_ms:.0f}ms",
                    "duration_ms": baseline.duration_ms,
                    "ok": baseline.exit_code == 0,
                },
            )
            await self._set_phase(
                run,
                AgentPhase.PLANNING,
                role_updates={"REPOSITORY_ANALYST": "completed"},
            )

            # 3. CODING AGENT <-> TESTING AGENT BOUNDED LOOP
            tests_passed = False
            for iteration in range(1, run.max_iterations + 1):
                run.iteration = iteration
                phase_plan = AgentPhase.PLANNING if iteration == 1 else AgentPhase.SELF_HEALING
                await self._set_phase(
                    run,
                    phase_plan,
                    role_updates={"CODING_AGENT": "running", "TESTING_AGENT": "pending"},
                )

                t_code = time.perf_counter()
                proposal, edited_paths = await self.coder.plan_and_implement(
                    tools=tools,
                    task_prompt=run.prompt,
                    repo_ctx=repo_ctx,
                    test_output=last_test_output,
                    iteration=iteration,
                )
                code_ms = round((time.perf_counter() - t_code) * 1000.0, 2)

                await self.event_bus.emit(
                    run.id,
                    EventType.REASONING,
                    phase_plan,
                    {
                        "title": f"Coding Agent (Iteration {iteration}) — Diagnosis & Plan",
                        "content": proposal.reasoning,
                        "plan": proposal.plan,
                    },
                )

                await self._set_phase(run, AgentPhase.CODING)
                if not edited_paths:
                    await self.event_bus.emit(
                        run.id,
                        EventType.TRACE,
                        AgentPhase.CODING,
                        {
                            "step": "Coding Agent",
                            "detail": "Coding Agent produced no file edits.",
                            "duration_ms": code_ms,
                            "ok": False,
                        },
                    )
                    break

                await self.event_bus.emit(
                    run.id,
                    EventType.TRACE,
                    AgentPhase.CODING,
                    {
                        "step": f"Coding Agent — Applied {len(edited_paths)} edit(s)",
                        "detail": f"{proposal.summary} ({', '.join(edited_paths)})",
                        "duration_ms": code_ms,
                        "ok": True,
                    },
                )

                await self._set_phase(
                    run,
                    AgentPhase.TESTING,
                    role_updates={"CODING_AGENT": "completed", "TESTING_AGENT": "running"},
                )
                await self.event_bus.emit(
                    run.id,
                    EventType.TERMINAL,
                    AgentPhase.TESTING,
                    {"stream": "cmd", "chunk": f"\n$ {run.test_command}\n"},
                )
                test_res = await self.tester.execute_tests(tools, run.test_command, on_output=_stream_terminal)
                last_test_output = f"EXIT_CODE={test_res.exit_code}\n{test_res.stdout}\n{test_res.stderr}"
                tests_passed = test_res.exit_code == 0

                await self.event_bus.emit(
                    run.id,
                    EventType.TRACE,
                    AgentPhase.TESTING,
                    {
                        "step": f"Testing Agent (Iteration {iteration})",
                        "detail": (
                            f"Tests PASSED in {test_res.duration_ms:.0f}ms"
                            if tests_passed
                            else f"Tests FAILED (exit={test_res.exit_code}); routing back to Coding Agent"
                        ),
                        "duration_ms": test_res.duration_ms,
                        "ok": tests_passed,
                    },
                )
                if tests_passed:
                    await self._set_phase(
                        run,
                        AgentPhase.REVIEWING,
                        role_updates={"TESTING_AGENT": "completed", "REVIEW_AGENT": "running"},
                    )
                    break

            # 4. REVIEW AGENT (Read-only independent inspection)
            if not tests_passed:
                await self._set_phase(
                    run,
                    AgentPhase.REVIEWING,
                    role_updates={"TESTING_AGENT": "failed", "REVIEW_AGENT": "running"},
                )

            t_review = time.perf_counter()
            review_report, diff_text, files_changed, lines_added, lines_removed = await self.reviewer.review(
                tools=tools,
                task_prompt=run.prompt,
                test_output=last_test_output,
                tests_passed=tests_passed,
            )
            review_ms = round((time.perf_counter() - t_review) * 1000.0, 2)

            run.patch_diff = diff_text
            run.files_changed = files_changed
            run.lines_added = lines_added
            run.lines_removed = lines_removed
            run.tests_passed = tests_passed
            run.review_status = review_report.status
            run.review_report = review_report

            await self.event_bus.emit(
                run.id,
                EventType.DIFF,
                AgentPhase.REVIEWING,
                {
                    "diff": diff_text,
                    "files_changed": files_changed,
                    "lines_added": lines_added,
                    "lines_removed": lines_removed,
                    "tests_passed": tests_passed,
                },
            )
            review_payload = (
                review_report.model_dump()
                if hasattr(review_report, "model_dump")
                else review_report.dict()
            )
            await self.event_bus.emit(run.id, EventType.REVIEW, AgentPhase.REVIEWING, review_payload)
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.REVIEWING,
                {
                    "step": f"Review Agent — {review_report.status}",
                    "detail": review_report.summary,
                    "duration_ms": review_ms,
                    "ok": review_report.status == "ACCEPTED",
                },
            )

            # 5. HUMAN APPROVAL GATE or FINAL DELIVERY + ARTIFACT BUNDLE
            if tests_passed:
                if run.require_approval:
                    await self._set_phase(
                        run,
                        AgentPhase.AWAITING_APPROVAL,
                        RunStatus.AWAITING_APPROVAL,
                        role_updates={"REVIEW_AGENT": "completed"},
                    )
                else:
                    run.completed_at = utc_now_iso()
                    await self._set_phase(
                        run,
                        AgentPhase.DONE,
                        RunStatus.COMPLETED,
                        role_updates={"REVIEW_AGENT": "completed"},
                    )
            else:
                run.error = "Test suite did not pass within max_iterations."
                run.completed_at = utc_now_iso()
                await self._set_phase(
                    run,
                    AgentPhase.FAILED,
                    RunStatus.FAILED,
                    role_updates={"REVIEW_AGENT": "completed"},
                )

            # Persist modified-project.zip & execution-report.json before workspace cleanup
            if workspace_path is not None:
                await asyncio.to_thread(self.artifacts.save_modified_zip, run.id, workspace_path)
            audits = await asyncio.to_thread(self.db.list_tool_audits, run.id)
            await asyncio.to_thread(self.artifacts.save_execution_report, run, audits)

        except asyncio.CancelledError:
            run.error = "Run cancelled by user."
            run.completed_at = utc_now_iso()
            await self._set_phase(run, AgentPhase.FAILED, RunStatus.CANCELLED)
            raise
        except Exception as exc:
            run.error = str(exc)
            run.completed_at = utc_now_iso()
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.FAILED,
                {"step": "Execution error", "detail": str(exc), "duration_ms": 0, "ok": False},
            )
            await self._set_phase(run, AgentPhase.FAILED, RunStatus.FAILED)
        finally:
            if sandbox_handle is not None:
                await self.sandbox_driver.stop(sandbox_handle)
            if workspace_path is not None:
                await self.repo_cache.cleanup_workspace(workspace_path)

        return run
