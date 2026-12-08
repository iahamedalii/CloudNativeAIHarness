"""End-to-end Phase 1 tests: 4 specialized roles, permissioned ToolRegistry, Review Agent, and Approval Gate."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

from app.agent.tools import ToolRegistry
from app.config import Settings
from app.db import Database
from app.main import DEMO_FIVE_AGENT_TASKS
from app.models import AgentPhase, AgentRole, RunStatus
from app.orchestrator.manager import OrchestratorManager
from app.sandbox.local_driver import LocalSandboxDriver
from app.streaming.event_bus import EventBus


class TestCodingHarnessPhase1(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="harness_p1_test_"))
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

    def test_four_roles_review_and_approval_gate(self) -> None:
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
                self.assertEqual(
                    run.status, RunStatus.AWAITING_APPROVAL, msg=f"Run {run.title} error: {run.error}"
                )
                self.assertEqual(run.phase, AgentPhase.AWAITING_APPROVAL)
                self.assertTrue(run.tests_passed)
                self.assertEqual(run.review_status, "ACCEPTED")
                self.assertIsNotNone(run.review_report)
                self.assertIn("diff --git", run.patch_diff)
                self.assertEqual(run.role_states["REPOSITORY_ANALYST"], "completed")
                self.assertEqual(run.role_states["CODING_AGENT"], "completed")
                self.assertEqual(run.role_states["TESTING_AGENT"], "completed")
                self.assertEqual(run.role_states["REVIEW_AGENT"], "completed")

                audits = db.list_tool_audits(run.id)
                roles_seen = {a.role for a in audits}
                self.assertEqual(
                    roles_seen,
                    {
                        AgentRole.REPOSITORY_ANALYST,
                        AgentRole.CODING_AGENT,
                        AgentRole.TESTING_AGENT,
                        AgentRole.REVIEW_AGENT,
                    },
                )

            # Approve first run, reject second run
            approved = await orchestrator.approve_run(finished[0].id)
            self.assertIsNotNone(approved)
            self.assertEqual(approved.status, RunStatus.COMPLETED)  # type: ignore[union-attr]

            rejected = await orchestrator.reject_run(finished[1].id, "Needs extra test coverage")
            self.assertIsNotNone(rejected)
            self.assertEqual(rejected.status, RunStatus.REJECTED)  # type: ignore[union-attr]

            metrics = await orchestrator.get_metrics()
            self.assertEqual(metrics.completed_runs, 1)
            self.assertEqual(metrics.awaiting_approval_runs, 3)
            self.assertEqual(metrics.failed_runs, 1)

        asyncio.run(_run())

    def test_tool_registry_enforces_role_permissions(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            driver = LocalSandboxDriver()
            ws = self.tmp / "perm_ws"
            handle = await driver.start("permtest", ws)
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

            audits = db.list_tool_audits("permtest")
            self.assertEqual(len(audits), 1)
            self.assertFalse(audits[0].allowed)
            self.assertEqual(audits[0].role, AgentRole.REPOSITORY_ANALYST)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
