"""Artifact storage manager for modified-project.zip and execution-report.json."""

from __future__ import annotations

import json
import shutil
import zipfile
from pathlib import Path
from typing import Optional

from app.models import AgentRun, ToolAuditRecord


class ArtifactManager:
    def __init__(self, artifacts_dir: Path):
        self.artifacts_dir = artifacts_dir
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)

    def _run_dir(self, run_id: str) -> Path:
        d = self.artifacts_dir / run_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def save_modified_zip(self, run_id: str, workspace_path: Path) -> Path:
        """Package the modified workspace (excluding .git and caches) into modified-project.zip."""
        out_path = self._run_dir(run_id) / "modified-project.zip"
        skip_dirs = {".git", "__pycache__", "node_modules", ".pytest_cache", ".mypy_cache"}
        with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(workspace_path.rglob("*")):
                if any(part in skip_dirs for part in path.parts):
                    continue
                if path.is_file():
                    zf.write(path, path.relative_to(workspace_path))
        return out_path

    def save_execution_report(self, run: AgentRun, tool_audits: list[ToolAuditRecord]) -> Path:
        """Persist a structured execution-report.json for audit and download."""
        out_path = self._run_dir(run.id) / "execution-report.json"
        review_data = None
        if run.review_report is not None:
            review_data = (
                run.review_report.model_dump()
                if hasattr(run.review_report, "model_dump")
                else run.review_report.dict()
            )
        report = {
            "task_id": run.id,
            "title": run.title,
            "repository": run.repo_url,
            "branch": run.branch,
            "prompt": run.prompt,
            "test_command": run.test_command,
            "status": run.status.value,
            "phase": run.phase.value,
            "iterations_used": run.iteration,
            "max_iterations": run.max_iterations,
            "sandbox": {
                "driver": run.sandbox_driver,
                "sandbox_id": run.sandbox_id,
                "cache_hit": run.cache_hit,
                "startup_ms": run.startup_ms,
            },
            "agent_roles": run.role_states,
            "tests_passed": run.tests_passed,
            "diff_stats": {
                "files_changed": run.files_changed,
                "lines_added": run.lines_added,
                "lines_removed": run.lines_removed,
            },
            "review": review_data,
            "tool_invocations_count": len(tool_audits),
            "tool_invocations": [
                {
                    "role": a.role.value,
                    "tool": a.tool_name,
                    "allowed": a.allowed,
                    "ok": a.ok,
                    "duration_ms": a.duration_ms,
                    "summary": a.summary,
                    "timestamp": a.timestamp,
                }
                for a in tool_audits
            ],
            "timestamps": {
                "created_at": run.created_at,
                "started_at": run.started_at,
                "completed_at": run.completed_at,
            },
            "error": run.error,
        }
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return out_path

    def get_artifact_path(self, run_id: str, filename: str) -> Optional[Path]:
        target = (self.artifacts_dir / run_id / filename).resolve()
        if not str(target).startswith(str(self.artifacts_dir.resolve())):
            return None
        return target if target.exists() and target.is_file() else None

    def delete_artifacts(self, run_ids: list[str]) -> None:
        for rid in run_ids:
            shutil.rmtree(self.artifacts_dir / rid, ignore_errors=True)
