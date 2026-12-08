"""Autonomous coding-agent execution loop.

Lifecycle:
  PROVISIONING -> ANALYZING -> PLANNING -> CODING -> TESTING
               -> (SELF_HEALING retry loop if tests fail)
               -> PATCH_DELIVERY -> DONE
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable, Awaitable

from app.agent.llm import LLMClient
from app.agent.tools import AgentToolbox
from app.cache.repo_cache import RepoCacheManager
from app.config import Settings
from app.models import AgentPhase, AgentRun, EventType, RunStatus, utc_now_iso
from app.sandbox.base import SandboxDriver
from app.streaming.event_bus import EventBus

PersistRunFn = Callable[[AgentRun], Awaitable[None]]


class AutonomousAgentLoop:
    def __init__(
        self,
        cfg: Settings,
        repo_cache: RepoCacheManager,
        sandbox_driver: SandboxDriver,
        llm_client: LLMClient,
        event_bus: EventBus,
        persist_run: PersistRunFn,
    ):
        self.cfg = cfg
        self.repo_cache = repo_cache
        self.sandbox_driver = sandbox_driver
        self.llm_client = llm_client
        self.event_bus = event_bus
        self.persist_run = persist_run

    async def _set_phase(self, run: AgentRun, phase: AgentPhase, status: RunStatus | None = None) -> None:
        run.phase = phase
        if status is not None:
            run.status = status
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
                "error": run.error,
            },
        )

    async def execute(self, run: AgentRun) -> AgentRun:
        workspace_path = None
        sandbox_handle = None
        run.started_at = utc_now_iso()

        try:
            # 1. PROVISIONING: Repo cache checkout + isolated sandbox boot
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

            toolbox = AgentToolbox(self.sandbox_driver, sandbox_handle)

            async def _stream_terminal(stream_name: str, chunk: str) -> None:
                await self.event_bus.emit(
                    run.id,
                    EventType.TERMINAL,
                    run.phase,
                    {"stream": stream_name, "chunk": chunk},
                )

            # 2. ANALYZING: Inspect repository tree & run baseline tests
            await self._set_phase(run, AgentPhase.ANALYZING)
            t_analyze = time.perf_counter()
            file_tree = toolbox.list_files()
            relevant_files = self._select_relevant_files(file_tree, run.prompt)
            file_contents = {f: toolbox.read_file(f) for f in relevant_files}

            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.ANALYZING,
                {
                    "step": "Repository analysis",
                    "detail": f"Indexed {len(file_tree)} files; loaded {len(relevant_files)} relevant files.",
                    "duration_ms": round((time.perf_counter() - t_analyze) * 1000.0, 2),
                    "ok": True,
                },
            )
            await self.event_bus.emit(
                run.id,
                EventType.REASONING,
                AgentPhase.ANALYZING,
                {
                    "title": "Repository Structure Inspected",
                    "content": (
                        f"Scanned {len(file_tree)} files in workspace. Selected {relevant_files} "
                        f"for deep inspection and running baseline test command `{run.test_command}`."
                    ),
                },
            )

            await self.event_bus.emit(
                run.id,
                EventType.TERMINAL,
                AgentPhase.ANALYZING,
                {"stream": "cmd", "chunk": f"$ {run.test_command}\n"},
            )
            baseline = await toolbox.run_command(run.test_command, timeout=60, on_output=_stream_terminal)
            last_test_output = f"EXIT_CODE={baseline.exit_code}\n{baseline.stdout}\n{baseline.stderr}"

            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.ANALYZING,
                {
                    "step": "Baseline test execution",
                    "detail": f"Exit code {baseline.exit_code} in {baseline.duration_ms:.0f}ms",
                    "duration_ms": baseline.duration_ms,
                    "ok": baseline.exit_code == 0,
                },
            )

            # 3. ITERATIVE AUTONOMOUS LOOP: PLAN -> CODE -> TEST -> SELF-HEAL
            tests_passed = False
            for iteration in range(1, run.max_iterations + 1):
                run.iteration = iteration
                phase_plan = AgentPhase.PLANNING if iteration == 1 else AgentPhase.SELF_HEALING
                await self._set_phase(run, phase_plan)

                t_llm = time.perf_counter()
                proposal = await self.llm_client.propose_patch(
                    task_prompt=run.prompt,
                    file_tree=file_tree,
                    file_contents=file_contents,
                    test_output=last_test_output,
                    iteration=iteration,
                )
                llm_ms = round((time.perf_counter() - t_llm) * 1000.0, 2)

                await self.event_bus.emit(
                    run.id,
                    EventType.REASONING,
                    phase_plan,
                    {
                        "title": f"Iteration {iteration}: Root Cause & Plan",
                        "content": proposal.reasoning,
                        "plan": proposal.plan,
                    },
                )
                await self.event_bus.emit(
                    run.id,
                    EventType.TRACE,
                    phase_plan,
                    {
                        "step": f"Iteration {iteration} planning",
                        "detail": proposal.summary,
                        "duration_ms": llm_ms,
                        "ok": True,
                    },
                )

                # CODING phase: apply proposed edits
                await self._set_phase(run, AgentPhase.CODING)
                if not proposal.edits:
                    await self.event_bus.emit(
                        run.id,
                        EventType.TRACE,
                        AgentPhase.CODING,
                        {
                            "step": "Code generation",
                            "detail": "Agent produced no file edits.",
                            "duration_ms": 0,
                            "ok": False,
                        },
                    )
                    break

                t_edit = time.perf_counter()
                edited_paths: list[str] = []
                for edit in proposal.edits:
                    line_count = toolbox.write_file(edit["path"], edit["content"])
                    file_contents[edit["path"]] = edit["content"]
                    edited_paths.append(f"{edit['path']} ({line_count} lines)")

                await self.event_bus.emit(
                    run.id,
                    EventType.TRACE,
                    AgentPhase.CODING,
                    {
                        "step": f"Apply {len(edited_paths)} file edit(s)",
                        "detail": ", ".join(edited_paths),
                        "duration_ms": round((time.perf_counter() - t_edit) * 1000.0, 2),
                        "ok": True,
                    },
                )

                # TESTING phase: verify inside isolated sandbox
                await self._set_phase(run, AgentPhase.TESTING)
                await self.event_bus.emit(
                    run.id,
                    EventType.TERMINAL,
                    AgentPhase.TESTING,
                    {"stream": "cmd", "chunk": f"\n$ {run.test_command}\n"},
                )
                test_res = await toolbox.run_command(run.test_command, timeout=60, on_output=_stream_terminal)
                last_test_output = f"EXIT_CODE={test_res.exit_code}\n{test_res.stdout}\n{test_res.stderr}"
                tests_passed = test_res.exit_code == 0

                await self.event_bus.emit(
                    run.id,
                    EventType.TRACE,
                    AgentPhase.TESTING,
                    {
                        "step": f"Iteration {iteration} test verification",
                        "detail": (
                            f"Tests PASSED in {test_res.duration_ms:.0f}ms"
                            if tests_passed
                            else f"Tests FAILED (exit={test_res.exit_code}); entering self-healing loop"
                        ),
                        "duration_ms": test_res.duration_ms,
                        "ok": tests_passed,
                    },
                )
                if tests_passed:
                    break

            # 4. PATCH DELIVERY: Generate unified git diff & stats
            await self._set_phase(run, AgentPhase.PATCH_DELIVERY)
            t_diff = time.perf_counter()
            diff_text, files_changed, lines_added, lines_removed = await toolbox.git_diff()
            run.patch_diff = diff_text
            run.files_changed = files_changed
            run.lines_added = lines_added
            run.lines_removed = lines_removed
            run.tests_passed = tests_passed

            await self.event_bus.emit(
                run.id,
                EventType.DIFF,
                AgentPhase.PATCH_DELIVERY,
                {
                    "diff": diff_text,
                    "files_changed": files_changed,
                    "lines_added": lines_added,
                    "lines_removed": lines_removed,
                    "tests_passed": tests_passed,
                },
            )
            await self.event_bus.emit(
                run.id,
                EventType.TRACE,
                AgentPhase.PATCH_DELIVERY,
                {
                    "step": "Patch delivery",
                    "detail": f"{files_changed} file(s) changed (+{lines_added} / -{lines_removed})",
                    "duration_ms": round((time.perf_counter() - t_diff) * 1000.0, 2),
                    "ok": bool(diff_text),
                },
            )

            run.completed_at = utc_now_iso()
            if tests_passed:
                await self._set_phase(run, AgentPhase.DONE, RunStatus.COMPLETED)
            else:
                run.error = "Test suite did not pass within max_iterations."
                await self._set_phase(run, AgentPhase.FAILED, RunStatus.FAILED)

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

    @staticmethod
    def _select_relevant_files(file_tree: list[str], prompt: str, limit: int = 8) -> list[str]:
        prompt_tokens = {tok.strip(".,:;()[]\"'").lower() for tok in prompt.split() if len(tok) > 2}
        scored: list[tuple[int, str]] = []
        for path in file_tree:
            lower_path = path.lower()
            score = sum(3 for tok in prompt_tokens if tok in lower_path)
            if lower_path.endswith((".py", ".ts", ".tsx", ".js", ".go", ".rs")):
                score += 1
            scored.append((score, path))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [p for _, p in scored[:limit]]
