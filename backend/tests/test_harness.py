"""End-to-end tests for the Cloud-Native AI Coding Harness (5 concurrent agents)."""

from __future__ import annotations

import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path

from app.config import Settings
from app.db import Database
from app.main import DEMO_FIVE_AGENT_TASKS
from app.models import RunStatus
from app.orchestrator.manager import OrchestratorManager
from app.streaming.event_bus import EventBus


class TestCodingHarness(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="harness_test_"))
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
            groq_model="llama-3.3-70b-versatile",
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

    def test_five_concurrent_agents_end_to_end(self) -> None:
        async def _run() -> None:
            db = Database(self.cfg.db_path)
            bus = EventBus(db)
            orchestrator = OrchestratorManager(self.cfg, db, bus)
            await orchestrator.initialize()

            # Submit all 5 sample bug-fix tasks concurrently
            runs = await orchestrator.submit_batch(DEMO_FIVE_AGENT_TASKS)
            self.assertEqual(len(runs), 5)

            await orchestrator.wait_all()

            completed_runs = db.list_runs(limit=10)
            self.assertEqual(len(completed_runs), 5)

            cache_hits = 0
            for run in completed_runs:
                self.assertEqual(run.status, RunStatus.COMPLETED, msg=f"Run {run.title} failed: {run.error}")
                self.assertTrue(run.tests_passed)
                self.assertIsNotNone(run.startup_ms)
                self.assertLess(run.startup_ms, 5000.0)
                self.assertGreater(run.files_changed, 0)
                self.assertIn("diff --git", run.patch_diff)
                if run.cache_hit:
                    cache_hits += 1

                events = db.list_events(run.id)
                event_types = {e.type.value for e in events}
                self.assertIn("startup_metrics", event_types)
                self.assertIn("reasoning", event_types)
                self.assertIn("terminal", event_types)
                self.assertIn("diff", event_types)

            # At least 4 of the 5 concurrent runs should hit the warm bare mirror cache
            self.assertGreaterEqual(cache_hits, 4)

            metrics = await orchestrator.get_metrics()
            self.assertEqual(metrics.completed_runs, 5)
            self.assertEqual(metrics.active_agents, 0)
            self.assertEqual(metrics.under_5s_rate, 100.0)

        asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
