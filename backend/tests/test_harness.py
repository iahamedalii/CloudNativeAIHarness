"""End-to-end Phase 1 + Phase 2 + Phase 3 + Ollama tests: 4 roles, RBAC, Artifacts, Safe ZIP, Worker Leases & Crash Recovery."""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from app.agent.llm import LLMClient
from app.agent.tools import ToolRegistry
from app.config import Settings
from app.db import Database
from app.main import DEMO_FIVE_AGENT_TASKS
from app.models import AgentPhase, AgentRole, RunStatus, TaskCreateRequest
from app.orchestrator.manager import OrchestratorManager
from app.queue import TaskQueue
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus
from app.worker import HarnessWorker


class TestCodingHarnessPhase3(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="harness_p3_test_"))
        project_root = Path(__file__).resolve().parents[2]
        self.cfg = Settings(
            max_concurrent_agents=5,
            max_agent_iterations=3,
            agent_timeout_seconds=120,
            sandbox_driver="local",
            sandbox_image="coding-harness-sandbox:latest",
            sandbox_cpu_limit="1.0",
            sandbox_memory_limit="1g",
            sandbox_pids_limit=128,
            sandbox_network_disabled=True,
            cache_dir=self.tmp / "cache",
            workspace_root=self.tmp / "workspaces",
            db_path=self.tmp / "harness.db",
            sample_repo_path=project_root / "sample_repo",
            llm_provider="demo",
            groq_api_key="",
            groq_model="openai/gpt-oss-120b",
            gemini_api_key="",
            gemini_model="gemini-2.5-flash",
            openai_api_key="",
            openai_model="gpt-4o",
            anthropic_api_key="",
            anthropic_model="claude-3-5-sonnet-20241022",
            cors_origins=["*"],
            database_url="",
            redis_url="",
            execution_mode="inline",
            worker_id="worker-test-1",
            worker_concurrency=2,
            lease_ttl_seconds=30,
            heartbeat_interval_seconds=5,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_four_roles_artifacts_approval_and_clear_history(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            orchestrator = OrchestratorManager(self.cfg, db, bus)
            await orchestrator.initialize()

            runs = await orchestrator.submit_batch(DEMO_FIVE_AGENT_TASKS[:5])
            self.assertEqual(len(runs), 5)
            await orchestrator.wait_all()

            finished = db.list_runs(limit=10)
            self.assertEqual(len(finished), 5)

            for run in finished:
                self.assertEqual(run.status, RunStatus.AWAITING_APPROVAL, msg=f"Run {run.title} error: {run.error}")
                self.assertEqual(run.review_status, "ACCEPTED")
                self.assertIn("diff --git", run.patch_diff)

                zip_path = orchestrator.artifacts.get_artifact_path(run.id, "modified-project.zip")
                rep_path = orchestrator.artifacts.get_artifact_path(run.id, "execution-report.json")
                self.assertIsNotNone(zip_path)
                self.assertIsNotNone(rep_path)
                report_data = json.loads(rep_path.read_text(encoding="utf-8"))  # type: ignore[union-attr]
                self.assertEqual(report_data["task_id"], run.id)
                self.assertTrue(report_data["tests_passed"])

                # Verify Phase 3 executor meta events appear in terminal stream
                term_events = [e for e in db.list_events(run.id) if e.type.value == "terminal"]
                self.assertTrue(any(e.payload.get("stream") == "meta" for e in term_events))

            approved = await orchestrator.approve_run(finished[0].id)
            self.assertIsNotNone(approved)
            self.assertEqual(approved.status, RunStatus.COMPLETED)  # type: ignore[union-attr]

            deleted = await orchestrator.clear_history()
            self.assertEqual(deleted, 5)
            self.assertEqual(len(db.list_runs(limit=10)), 0)

        asyncio.run(_run())

    def test_safe_zip_upload_and_traversal_block(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            orchestrator = OrchestratorManager(self.cfg, db, bus)
            await orchestrator.initialize()

            bad_buf = io.BytesIO()
            with zipfile.ZipFile(bad_buf, "w") as zf:
                zf.writestr("../escape.txt", "evil")
            with self.assertRaises(ValueError):
                await orchestrator.repo_cache.ingest_zip_upload("bad.zip", bad_buf.getvalue())

            good_buf = io.BytesIO()
            with zipfile.ZipFile(good_buf, "w", zipfile.ZIP_DEFLATED) as zf:
                for p in sorted(self.cfg.sample_repo_path.rglob("*")):
                    if p.is_file() and "__pycache__" not in p.parts:
                        zf.write(p, f"my_proj/{p.relative_to(self.cfg.sample_repo_path)}")

            repo_url = await orchestrator.repo_cache.ingest_zip_upload("my_proj.zip", good_buf.getvalue())
            self.assertTrue(repo_url.startswith("zip://"))

            run = await orchestrator.submit_task(
                TaskCreateRequest(
                    title="ZIP Calculator Fix",
                    repo_url=repo_url,
                    prompt="Fix compound_interest and safe_divide in src/calculator.py.",
                    test_command="python3 -m unittest tests/test_calculator.py -v",
                )
            )
            await orchestrator.wait_all()
            done = db.get_run(run.id)
            self.assertIsNotNone(done)
            self.assertEqual(done.status, RunStatus.AWAITING_APPROVAL)  # type: ignore[union-attr]
            self.assertIn("diff --git", done.patch_diff)  # type: ignore[union-attr]

        asyncio.run(_run())

    def test_tool_registry_enforces_role_permissions(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            driver = LocalSandboxDriver()
            handle = await driver.start("permtest", self.tmp / "perm_ws")
            tools = ToolRegistry(
                run_id="permtest",
                driver=driver,
                handle=handle,
                db=db,
                event_bus=bus,
                get_phase=lambda: AgentPhase.ANALYZING,
            )
            with self.assertRaises(PermissionError):
                await tools.edit_file(AgentRole.REPOSITORY_ANALYST, "evil.py", "print('nope')")

        asyncio.run(_run())

    def test_distributed_worker_mode_leases_and_crash_recovery(self) -> None:
        async def _run() -> None:
            worker_cfg = replace(self.cfg, execution_mode="worker")
            db = Database(worker_cfg.db_path)
            bus = EventBus(db)
            queue = TaskQueue()
            orchestrator = OrchestratorManager(worker_cfg, db, bus, task_queue=queue)
            await orchestrator.initialize()

            # 1. Submitting in worker mode queues job without executing inline
            submitted = await orchestrator.submit_task(DEMO_FIVE_AGENT_TASKS[0])
            self.assertEqual(submitted.status, RunStatus.QUEUED)

            dequeued_id = await queue.dequeue(timeout=1)
            self.assertEqual(dequeued_id, submitted.id)

            # 2. Worker executes claimed run end-to-end and records worker_id
            worker = HarnessWorker(worker_cfg, db, bus, queue, worker_id="worker-alpha")
            await worker.initialize()
            await queue.register_worker_heartbeat("worker-alpha", active_runs=1, concurrency=3, sandbox_driver="local")

            result = await worker.process_run_id(submitted.id)
            self.assertIsNotNone(result)
            self.assertEqual(result.status, RunStatus.AWAITING_APPROVAL)  # type: ignore[union-attr]
            self.assertEqual(result.worker_id, "worker-alpha")  # type: ignore[union-attr]
            self.assertEqual(result.attempt_count, 1)  # type: ignore[union-attr]

            # Double-claiming an already-claimed run must return None
            duplicate = db.claim_run(submitted.id, "worker-beta", lease_ttl_seconds=30)
            self.assertIsNone(duplicate)

            # Metrics report active worker + backends
            metrics = await orchestrator.get_metrics()
            self.assertEqual(metrics.active_workers, 1)
            self.assertEqual(metrics.worker_ids, ["worker-alpha"])
            self.assertEqual(metrics.execution_mode, "worker")

            # 3. Crash recovery: expired lease on attempt 1 re-queues the run
            crashed = await orchestrator.submit_task(DEMO_FIVE_AGENT_TASKS[1])
            claimed = db.claim_run(crashed.id, "worker-dead", lease_ttl_seconds=30)
            self.assertIsNotNone(claimed)
            assert claimed is not None
            claimed.lease_expires_at = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
            db.save_run(claimed)

            reclaimed = db.reclaim_stale_runs(max_attempts=2)
            self.assertEqual(reclaimed, [crashed.id])
            recovered = db.get_run(crashed.id)
            self.assertIsNotNone(recovered)
            self.assertEqual(recovered.status, RunStatus.QUEUED)  # type: ignore[union-attr]

        asyncio.run(_run())

    def test_planner_fanout_parallel_subtasks_merge_and_approval(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            orchestrator = OrchestratorManager(self.cfg, db, bus)
            await orchestrator.initialize()

            parent = await orchestrator.submit_task(
                TaskCreateRequest(
                    title="Fix calculator & interval scheduler (Fan-Out)",
                    repo_url="sample://local",
                    prompt="Fix compound_interest and safe_divide in src/calculator.py, and fix merge_intervals in src/scheduler.py.",
                    test_command="python3 -m unittest tests/test_calculator.py tests/test_scheduler.py -v",
                    fanout=True,
                    max_subtasks=2,
                )
            )
            await orchestrator.wait_all()

            done_parent = db.get_run(parent.id)
            self.assertIsNotNone(done_parent)
            assert done_parent is not None
            self.assertTrue(done_parent.is_fanout_parent)
            self.assertEqual(len(done_parent.subtask_ids), 2)
            self.assertEqual(
                done_parent.status,
                RunStatus.AWAITING_APPROVAL,
                msg=f"Fan-out parent error: {done_parent.error}",
            )
            self.assertEqual(done_parent.files_changed, 2)
            self.assertIn("src/calculator.py", done_parent.patch_diff)
            self.assertIn("src/scheduler.py", done_parent.patch_diff)
            self.assertEqual(done_parent.review_status, "ACCEPTED")

            for cid in done_parent.subtask_ids:
                child = db.get_run(cid)
                self.assertIsNotNone(child)
                assert child is not None
                self.assertEqual(child.parent_run_id, done_parent.id)
                self.assertEqual(child.status, RunStatus.COMPLETED)

        asyncio.run(_run())

    def test_ollama_provider_dispatch_and_think_tag_stripping(self) -> None:
        async def _run() -> None:
            ollama_cfg = replace(
                self.cfg,
                llm_provider="ollama",
                ollama_base_url="http://host.docker.internal:11434",
                ollama_model="qwen3:8b",
            )
            client = LLMClient(ollama_cfg)
            mock_resp = {
                "message": {
                    "content": (
                        "<think>Checking the formula bug in calculator.py...</think>\n"
                        '{"reasoning": "Fixed bug", "plan": ["Update"], '
                        '"edits": [{"path": "src/a.py", "content": "x = 1\\n"}], '
                        '"summary": "Fixed src/a.py"}'
                    )
                }
            }
            with patch.object(LLMClient, "_post_with_retry", new=AsyncMock(return_value=mock_resp)) as mocked:
                proposal = await client.propose_patch(
                    task_prompt="Fix a.py",
                    file_tree=["src/a.py"],
                    file_contents={"src/a.py": "x = 0\n"},
                    test_output="AssertionError",
                    iteration=1,
                )
                self.assertEqual(proposal.summary, "Fixed src/a.py")
                self.assertEqual(proposal.edits, [{"path": "src/a.py", "content": "x = 1\n"}])
                called_url = mocked.call_args.args[0]
                called_body = mocked.call_args.args[1]
                self.assertEqual(called_url, "http://host.docker.internal:11434/api/chat")
                self.assertEqual(called_body["model"], "qwen3:8b")
                self.assertIs(called_body["think"], False)
                self.assertEqual(called_body["format"], "json")

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
