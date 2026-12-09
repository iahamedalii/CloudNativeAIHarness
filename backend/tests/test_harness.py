"""End-to-end Phase 1 + Phase 2 tests: 4 roles, RBAC ToolRegistry, Approval Gate, Safe ZIP Upload, Artifacts, Clear History."""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.agent.tools import ToolRegistry
from app.config import Settings
from app.db import Database
from app.main import DEMO_FIVE_AGENT_TASKS
from app.models import AgentPhase, AgentRole, RunStatus, TaskCreateRequest
from app.orchestrator.manager import OrchestratorManager
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus


class TestCodingHarnessPhase2(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="harness_p2_test_"))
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
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_four_roles_artifacts_approval_and_clear_history(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            orchestrator = OrchestratorManager(self.cfg, db, bus)
            await orchestrator.initialize()

            runs = await orchestrator.submit_batch(DEMO_FIVE_AGENT_TASKS)
            self.assertEqual(len(runs), 5)
            await orchestrator.wait_all()

            finished = db.list_runs(limit=10)
            self.assertEqual(len(finished), 5)

            for run in finished:
                self.assertEqual(run.status, RunStatus.AWAITING_APPROVAL, msg=f"Run {run.title} error: {run.error}")
                self.assertEqual(run.review_status, "ACCEPTED")
                self.assertIn("diff --git", run.patch_diff)

                # Verify Phase 2 artifact bundle exists
                zip_path = orchestrator.artifacts.get_artifact_path(run.id, "modified-project.zip")
                rep_path = orchestrator.artifacts.get_artifact_path(run.id, "execution-report.json")
                self.assertIsNotNone(zip_path)
                self.assertIsNotNone(rep_path)
                report_data = json.loads(rep_path.read_text(encoding="utf-8"))  # type: ignore[union-attr]
                self.assertEqual(report_data["task_id"], run.id)
                self.assertTrue(report_data["tests_passed"])

            approved = await orchestrator.approve_run(finished[0].id)
            self.assertIsNotNone(approved)
            self.assertEqual(approved.status, RunStatus.COMPLETED)  # type: ignore[union-attr]

            # Clear finished runs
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

            # 1. Malicious path traversal ZIP must be rejected
            bad_buf = io.BytesIO()
            with zipfile.ZipFile(bad_buf, "w") as zf:
                zf.writestr("../escape.txt", "evil")
            with self.assertRaises(ValueError):
                await orchestrator.repo_cache.ingest_zip_upload("bad.zip", bad_buf.getvalue())

            # 2. Valid ZIP of sample_repo must ingest and run end-to-end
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


if __name__ == "__main__":
    unittest.main()
