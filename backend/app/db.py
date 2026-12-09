"""Thread-safe SQLite persistence for runs, streaming events, and tool audit logs."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Optional

from app.models import (
    AgentPhase,
    AgentRole,
    AgentRun,
    EventType,
    ReviewReport,
    RunStatus,
    StreamEvent,
    ToolAuditRecord,
)


class Database:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    repo_url TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    test_command TEXT NOT NULL,
                    branch TEXT NOT NULL,
                    status TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    iteration INTEGER NOT NULL,
                    max_iterations INTEGER NOT NULL,
                    require_approval INTEGER NOT NULL DEFAULT 1,
                    sandbox_driver TEXT NOT NULL DEFAULT '',
                    sandbox_id TEXT NOT NULL DEFAULT '',
                    cache_hit INTEGER,
                    startup_ms REAL,
                    tests_passed INTEGER,
                    patch_diff TEXT NOT NULL DEFAULT '',
                    files_changed INTEGER NOT NULL DEFAULT 0,
                    lines_added INTEGER NOT NULL DEFAULT 0,
                    lines_removed INTEGER NOT NULL DEFAULT 0,
                    review_status TEXT NOT NULL DEFAULT '',
                    review_report_json TEXT,
                    role_states_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT
                )
                """
            )
            existing_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(runs)").fetchall()
            }
            migrations = [
                ("require_approval", "INTEGER NOT NULL DEFAULT 1"),
                ("review_status", "TEXT NOT NULL DEFAULT ''"),
                ("review_report_json", "TEXT"),
                ("role_states_json", "TEXT"),
            ]
            for col_name, col_def in migrations:
                if col_name not in existing_cols:
                    conn.execute(f"ALTER TABLE runs ADD COLUMN {col_name} {col_def}")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    phase TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_events_run_id ON events(run_id, timestamp)")

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tool_audits (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    allowed INTEGER NOT NULL,
                    ok INTEGER NOT NULL,
                    duration_ms REAL NOT NULL,
                    summary TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES runs(id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tool_audits_run_id ON tool_audits(run_id)")
            conn.commit()

    def save_run(self, run: AgentRun) -> None:
        review_json = None
        if run.review_report is not None:
            data = (
                run.review_report.model_dump()
                if hasattr(run.review_report, "model_dump")
                else run.review_report.dict()
            )
            review_json = json.dumps(data)

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs (
                    id, title, repo_url, prompt, test_command, branch,
                    status, phase, iteration, max_iterations, require_approval,
                    sandbox_driver, sandbox_id, cache_hit, startup_ms, tests_passed,
                    patch_diff, files_changed, lines_added, lines_removed,
                    review_status, review_report_json, role_states_json,
                    error, created_at, started_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.id,
                    run.title,
                    run.repo_url,
                    run.prompt,
                    run.test_command,
                    run.branch,
                    run.status.value,
                    run.phase.value,
                    run.iteration,
                    run.max_iterations,
                    int(run.require_approval),
                    run.sandbox_driver,
                    run.sandbox_id,
                    None if run.cache_hit is None else int(run.cache_hit),
                    run.startup_ms,
                    None if run.tests_passed is None else int(run.tests_passed),
                    run.patch_diff,
                    run.files_changed,
                    run.lines_added,
                    run.lines_removed,
                    run.review_status,
                    review_json,
                    json.dumps(run.role_states),
                    run.error,
                    run.created_at,
                    run.started_at,
                    run.completed_at,
                ),
            )
            conn.commit()

    def get_run(self, run_id: str) -> Optional[AgentRun]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row else None

    def list_runs(self, limit: int = 100) -> list[AgentRun]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_run(row) for row in rows]

    def clear_finished_runs(self) -> list[str]:
        """Delete all non-active runs, their events, and tool audits; return deleted run IDs."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id FROM runs WHERE status NOT IN ('queued', 'running')"
            ).fetchall()
            ids = [r["id"] for r in rows]
            if not ids:
                return []
            placeholders = ",".join("?" for _ in ids)
            conn.execute(f"DELETE FROM events WHERE run_id IN ({placeholders})", ids)
            conn.execute(f"DELETE FROM tool_audits WHERE run_id IN ({placeholders})", ids)
            conn.execute(f"DELETE FROM runs WHERE id IN ({placeholders})", ids)
            conn.commit()
            return ids

    def save_event(self, event: StreamEvent) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO events (id, run_id, type, phase, timestamp, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.id,
                    event.run_id,
                    event.type.value,
                    event.phase.value,
                    event.timestamp,
                    json.dumps(event.payload),
                ),
            )
            conn.commit()

    def list_events(self, run_id: str) -> list[StreamEvent]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM events WHERE run_id = ? ORDER BY rowid ASC",
                (run_id,),
            ).fetchall()
            return [
                StreamEvent(
                    id=row["id"],
                    run_id=row["run_id"],
                    type=EventType(row["type"]),
                    phase=AgentPhase(row["phase"]),
                    timestamp=row["timestamp"],
                    payload=json.loads(row["payload_json"]),
                )
                for row in rows
            ]

    def save_tool_audit(self, record: ToolAuditRecord) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tool_audits (
                    id, run_id, role, tool_name, arguments_json,
                    allowed, ok, duration_ms, summary, timestamp
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.run_id,
                    record.role.value,
                    record.tool_name,
                    json.dumps(record.arguments),
                    int(record.allowed),
                    int(record.ok),
                    record.duration_ms,
                    record.summary,
                    record.timestamp,
                ),
            )
            conn.commit()

    def list_tool_audits(self, run_id: str) -> list[ToolAuditRecord]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tool_audits WHERE run_id = ? ORDER BY rowid ASC",
                (run_id,),
            ).fetchall()
            return [
                ToolAuditRecord(
                    id=row["id"],
                    run_id=row["run_id"],
                    role=AgentRole(row["role"]),
                    tool_name=row["tool_name"],
                    arguments=json.loads(row["arguments_json"]),
                    allowed=bool(row["allowed"]),
                    ok=bool(row["ok"]),
                    duration_ms=row["duration_ms"],
                    summary=row["summary"],
                    timestamp=row["timestamp"],
                )
                for row in rows
            ]

    @staticmethod
    def _row_to_run(row: sqlite3.Row) -> AgentRun:
        review_report = None
        if row["review_report_json"]:
            review_report = ReviewReport(**json.loads(row["review_report_json"]))

        role_states = (
            json.loads(row["role_states_json"])
            if row["role_states_json"]
            else {
                "REPOSITORY_ANALYST": "pending",
                "CODING_AGENT": "pending",
                "TESTING_AGENT": "pending",
                "REVIEW_AGENT": "pending",
            }
        )

        return AgentRun(
            id=row["id"],
            title=row["title"],
            repo_url=row["repo_url"],
            prompt=row["prompt"],
            test_command=row["test_command"],
            branch=row["branch"],
            status=RunStatus(row["status"]),
            phase=AgentPhase(row["phase"]),
            iteration=row["iteration"],
            max_iterations=row["max_iterations"],
            require_approval=bool(row["require_approval"]),
            sandbox_driver=row["sandbox_driver"],
            sandbox_id=row["sandbox_id"],
            cache_hit=None if row["cache_hit"] is None else bool(row["cache_hit"]),
            startup_ms=row["startup_ms"],
            tests_passed=None if row["tests_passed"] is None else bool(row["tests_passed"]),
            patch_diff=row["patch_diff"],
            files_changed=row["files_changed"],
            lines_added=row["lines_added"],
            lines_removed=row["lines_removed"],
            review_status=row["review_status"] or "",
            review_report=review_report,
            role_states=role_states,
            error=row["error"],
            created_at=row["created_at"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )
