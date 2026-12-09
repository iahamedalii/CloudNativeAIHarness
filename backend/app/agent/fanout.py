"""Planner / Fan-Out Coordinator: decomposes 1 task into 2-3 parallel subtasks, executes across workers, merges & verifies."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Awaitable, Callable

from app.agent.llm import LLMClient
from app.agent.roles import RepositoryAnalystAgent, ReviewAgent, TestingAgent
from app.agent.tools import ToolRegistry
from app.artifacts import ArtifactManager
from app.cache.repo_cache import RepoCacheManager
from app.config import Settings
from app.db import Database
from app.models import (
    AgentPhase,
    AgentRun,
    EventType,
    RunStatus,
    utc_now_iso,
)
from app.sandbox.base import SandboxDriver
from app.streaming.event_bus import EventBus

PersistRunFn = Callable[[AgentRun], Awaitable[None]]
EnqueueChildFn = Callable[[AgentRun], Awaitable[None]]


class FanoutCoordinator:
    """Orchestrates a parent task: Plan -> Fan-Out 2-3 child runs -> Fan-In patch merge -> Integration test & review."""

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
        enqueue_child: EnqueueChildFn,
    ):
        self.cfg = cfg
        self.db = db
        self.repo_cache = repo_cache
        self.artifacts = artifacts
        self.sandbox_driver = sandbox_driver
        self.llm_client = llm_client
        self.event_bus = event_bus
        self.persist_run = persist_run
        self.enqueue_child = enqueue_child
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
                "worker_id": run.worker_id,
                "sandbox_id": run.sandbox_id,
                "subtask_ids": run.subtask_ids,
                "files_changed": run.files_changed,
                "lines_added": run.lines_added,
                "lines_removed": run.lines_removed,
                "review_status": run.review_status,
                "role_states": run.role_states,
                "error": run.error,
            },
        )

    async def _term_meta(self, run: AgentRun, message: str) -> None:
        await self.event_bus.emit(
            run.id,
            EventType.TERMINAL,
            run.phase,
            {"stream": "meta", "chunk": f"[fan-out] {message}\n"},
        )

    @staticmethod
    def _fail_active_roles(run: AgentRun) -> None:
        for k, v in list(run.role_states.items()):
            if v == "running":
                run.role_states[k] = "failed"

    async def execute(self, run: AgentRun) -> AgentRun:
        workspace_path = None
        sandbox_handle = None
        run.started_at = run.started_at or utc_now_iso()
        worker_label = run.worker_id or "inline-orchestrator"

        try:
            # 1. PROVISIONING + REPO TREE DISCOVERY
            await self._set_phase(
                run,
                AgentPhase.PROVISIONING,
                RunStatus.RUNNING,
                role_updates={"REPOSITORY_ANALYST": "running"},
            )
            t0 = time.perf_counter()
            prepared = await self.repo_cache.prepare_workspace(run.id, run.repo_url, run.branch)
            workspace_path = prepared.workspace_path
            file_tree = sorted(
                str(p.relative_to(workspace_path))
                for p in workspace_path.rglob("*")
                if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
            )

            await self._term_meta(
                run,
                f"worker={worker_label} | planning up to {run.max_subtasks} parallel subtasks across {len(file_tree)} files",
            )

            if not (run.test_command or "").strip():
                pkg_path = workspace_path / "package.json"
                mk_path = workspace_path / "Makefile"
                run.test_command = RepositoryAnalystAgent.detect_test_command(
                    file_tree,
                    package_json_text=pkg_path.read_text(encoding="utf-8", errors="replace") if pkg_path.is_file() else None,
                    makefile_text=mk_path.read_text(encoding="utf-8", errors="replace") if mk_path.is_file() else None,
                )
                await self.persist_run(run)
                await self._term_meta(run, f"Auto-detected test command: {run.test_command}")

            # 2. PLANNER DECOMPOSITION (2-3 non-overlapping subtasks)
            await self._set_phase(run, AgentPhase.PLANNING)
            t_plan = time.perf_counter()
            subtask_specs = await self.llm_client.plan_subtasks(
                task_prompt=run.prompt,
                file_tree=file_tree,
                default_test_command=run.test_command,
                max_subtasks=min(3, max(2, run.max_subtasks)),
            )
            plan_ms = round((time.perf_counter() - t_plan) * 1000.0, 2)

            await self.event_bus.emit(
                run.id,
                EventType.REASONING,
                AgentPhase.PLANNING,
                {
                    "title": f"Planner Agent — Split into {len(subtask_specs)} Parallel Subtasks",
                    "content": "Decomposed the request into independent subtasks for parallel execution across workers.",
                    "plan": [f"{s['title']} ({s['test_command']})" for s in subtask_specs],
                },
            )
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.PLANNING,
                {
                    "step": f"Planner Agent — Decomposed into {len(subtask_specs)} subtasks",
                    "detail": " | ".join(s["title"] for s in subtask_specs),
                    "duration_ms": plan_ms,
                    "ok": True,
                },
            )

            # 3. FAN-OUT: Spawn child runs into Redis / worker pool
            child_runs: list[AgentRun] = []
            for idx, spec in enumerate(subtask_specs, start=1):
                cid = uuid.uuid4().hex[:10]
                child = AgentRun(
                    id=cid,
                    title=f"[{idx}/{len(subtask_specs)}] {spec['title']}"[:140],
                    repo_url=run.repo_url,
                    prompt=spec["prompt"],
                    test_command=spec["test_command"],
                    branch=run.branch,
                    status=RunStatus.QUEUED,
                    phase=AgentPhase.QUEUED,
                    max_iterations=run.max_iterations,
                    require_approval=False,  # Parent owns the unified Human Approval Gate
                    parent_run_id=run.id,
                    is_fanout_parent=False,
                    sandbox_driver=self.sandbox_driver.name,
                )
                child_runs.append(child)

            run.subtask_ids = [c.id for c in child_runs]
            await self._set_phase(
                run,
                AgentPhase.CODING,
                role_updates={"REPOSITORY_ANALYST": "completed", "CODING_AGENT": "running"},
            )
            await self._term_meta(
                run,
                f"Dispatching {len(child_runs)} child subtasks to worker pool: {', '.join(run.subtask_ids)}",
            )

            for child in child_runs:
                await self.enqueue_child(child)

            # 4. WAIT FOR ALL CHILD SUBTASKS TO FINISH
            t_wait = time.perf_counter()
            deadline = time.monotonic() + max(120, self.cfg.agent_timeout_seconds - 30)
            terminal_states = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED, RunStatus.REJECTED}

            latest_children: list[AgentRun] = []
            while True:
                latest_children = [
                    r for cid in run.subtask_ids if (r := await asyncio.to_thread(self.db.get_run, cid)) is not None
                ]
                if len(latest_children) == len(run.subtask_ids) and all(
                    c.status in terminal_states for c in latest_children
                ):
                    break
                if time.monotonic() > deadline:
                    raise RuntimeError("Timed out waiting for parallel fan-out subtasks to finish.")
                await asyncio.sleep(1.0)

            wait_ms = round((time.perf_counter() - t_wait) * 1000.0, 2)
            succeeded = [c for c in latest_children if c.status == RunStatus.COMPLETED and c.patch_diff.strip()]
            failed_children = [c for c in latest_children if c.status != RunStatus.COMPLETED]

            await self._term_meta(
                run,
                f"Subtasks finished in {wait_ms:.0f}ms: {len(succeeded)}/{len(latest_children)} succeeded",
            )
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.CODING,
                {
                    "step": f"Parallel Subtasks Completed ({len(succeeded)}/{len(latest_children)})",
                    "detail": ", ".join(f"{c.title} [{c.status.value}]" for c in latest_children),
                    "duration_ms": wait_ms,
                    "ok": len(failed_children) == 0 and len(succeeded) > 0,
                },
            )

            if not succeeded:
                reasons = "; ".join(f"{c.title}: {c.error or c.status.value}" for c in failed_children)
                raise RuntimeError(f"All fan-out subtasks failed: {reasons}")

            # 5. FAN-IN: Boot integration sandbox, apply all child patches, run full test suite
            sandbox_handle = await self.sandbox_driver.start(run.id, workspace_path)
            total_startup_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            run.sandbox_driver = sandbox_handle.driver
            run.sandbox_id = sandbox_handle.sandbox_id
            run.cache_hit = prepared.cache_hit
            run.startup_ms = round(sandbox_handle.boot_ms + prepared.prepare_ms, 2)
            run.iteration = 1
            await self.persist_run(run)

            tools = ToolRegistry(
                run_id=run.id,
                driver=self.sandbox_driver,
                handle=sandbox_handle,
                db=self.db,
                event_bus=self.event_bus,
                get_phase=lambda: run.phase,
            )

            for idx, child in enumerate(succeeded, start=1):
                patch_file = workspace_path / f".subtask_{idx}.patch"
                patch_file.write_text(child.patch_diff, encoding="utf-8")
                try:
                    proc = await asyncio.create_subprocess_exec(
                        "git",
                        "-C",
                        str(workspace_path),
                        "-c",
                        f"safe.directory={workspace_path}",
                        "apply",
                        "--whitespace=nowarn",
                        str(patch_file),
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE,
                    )
                    _out, err = await proc.communicate()
                finally:
                    patch_file.unlink(missing_ok=True)
                if proc.returncode != 0:
                    raise RuntimeError(
                        f"Merge conflict applying patch from subtask '{child.title}': {err.decode('utf-8', errors='replace').strip()}"
                    )
                await self._term_meta(run, f"Merged patch from subtask {idx}: {child.title}")

            await self._set_phase(
                run,
                AgentPhase.TESTING,
                role_updates={"CODING_AGENT": "completed", "TESTING_AGENT": "running"},
            )

            async def _stream_terminal(stream_name: str, chunk: str) -> None:
                await self.event_bus.emit(
                    run.id,
                    EventType.TERMINAL,
                    run.phase,
                    {"stream": stream_name, "chunk": chunk},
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

            await self._term_meta(
                run,
                f"Integration tests {'PASSED' if tests_passed else 'FAILED'} (exit={test_res.exit_code}, {test_res.duration_ms:.0f}ms)",
            )
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.TESTING,
                {
                    "step": "Testing Agent — Unified Integration Verification",
                    "detail": (
                        f"All merged patches passed full test suite in {test_res.duration_ms:.0f}ms"
                        if tests_passed
                        else f"Integration test suite failed (exit={test_res.exit_code})"
                    ),
                    "duration_ms": test_res.duration_ms,
                    "ok": tests_passed,
                },
            )

            # 6. UNIFIED REVIEW AGENT
            await self._set_phase(
                run,
                AgentPhase.REVIEWING,
                role_updates={
                    "TESTING_AGENT": "completed" if tests_passed else "failed",
                    "REVIEW_AGENT": "running",
                },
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
                    "step": f"Review Agent — Unified Patch {review_report.status}",
                    "detail": review_report.summary,
                    "duration_ms": review_ms,
                    "ok": review_report.status == "ACCEPTED",
                },
            )

            # 7. APPROVAL GATE + UNIFIED ARTIFACT BUNDLE
            if tests_passed:
                if run.require_approval:
                    await self._set_phase(
                        run,
                        AgentPhase.AWAITING_APPROVAL,
                        RunStatus.AWAITING_APPROVAL,
                        role_updates={"REVIEW_AGENT": "completed"},
                    )
                    await self._term_meta(
                        run,
                        f"Unified fan-out patch ready ({files_changed} files, +{lines_added}/-{lines_removed}) — awaiting approval.",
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
                run.error = "Unified integration test suite failed after merging subtasks."
                run.completed_at = utc_now_iso()
                await self._set_phase(
                    run,
                    AgentPhase.FAILED,
                    RunStatus.FAILED,
                    role_updates={"REVIEW_AGENT": "completed"},
                )

            if workspace_path is not None:
                await asyncio.to_thread(self.artifacts.save_modified_zip, run.id, workspace_path)
            audits = await asyncio.to_thread(self.db.list_tool_audits, run.id)
            await asyncio.to_thread(self.artifacts.save_execution_report, run, audits)

        except asyncio.CancelledError:
            self._fail_active_roles(run)
            run.error = "Fan-out run cancelled by user."
            run.completed_at = utc_now_iso()
            await self._term_meta(run, "Fan-out run cancelled by user.")
            await self._set_phase(run, AgentPhase.FAILED, RunStatus.CANCELLED)
            raise
        except Exception as exc:
            self._fail_active_roles(run)
            err_msg = str(exc).strip() or f"{type(exc).__name__}: fan-out coordination failed"
            run.error = err_msg
            run.completed_at = utc_now_iso()
            await self._term_meta(run, f"Fan-out error: {err_msg}")
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.FAILED,
                {"step": "Fan-out execution error", "detail": err_msg, "duration_ms": 0, "ok": False},
            )
            await self._set_phase(run, AgentPhase.FAILED, RunStatus.FAILED)
        finally:
            if sandbox_handle is not None:
                await self.sandbox_driver.stop(sandbox_handle)
            if workspace_path is not None:
                await self.repo_cache.cleanup_workspace(workspace_path)

        return run
