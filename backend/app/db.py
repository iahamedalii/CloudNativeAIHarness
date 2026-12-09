"""Dual-backend persistence (PostgreSQL via SQLAlchemy 2.0 + SQLite fallback) with execution leases."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from app.models import (
    AgentPhase,
    AgentRole,
    AgentRun,
    EventType,
    ReviewReport,
    RunStatus,
    StreamEvent,
    ToolAuditRecord,
    utc_now_iso,
)


def _future_iso(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


class Database:
    """Thread-safe persistence supporting PostgreSQL (SQLAlchemy 2.0) and SQLite."""

    def __init__(self, db_path: Path, database_url: str = ""):
        self.db_path = db_path
        self.database_url = database_url.strip()
        self._is_postgres = self.database_url.startswith(("postgresql", "postgres"))
        self._lock = threading.Lock()
        self._engine: Any = None
        self._text: Any = None

        if self._is_postgres:
            from sqlalchemy import create_engine, text  # type: ignore[import-not-found]

            url = self.database_url
            if url.startswith("postgres://"):
                url = "postgresql+psycopg2://" + url[len("postgres://") :]
            self._engine = create_engine(
                url,
                pool_pre_ping=True,
                pool_size=10,
                max_overflow=20,
                future=True,
            )
            self._text = text
            self._init_postgres_schema()
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_sqlite_schema()

    @property
    def backend_name(self) -> str:
        return "postgresql" if self._is_postgres else "sqlite"

    # ------------------------------------------------------------------
    # Schema initialization
    # ------------------------------------------------------------------
    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_sqlite_schema(self) -> None:
        with self._lock, self._connect_sqlite() as conn:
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
                    parent_run_id TEXT,
                    is_fanout_parent INTEGER NOT NULL DEFAULT 0,
                    subtask_ids_json TEXT,
                    max_subtasks INTEGER NOT NULL DEFAULT 2,
                    sandbox_driver TEXT NOT NULL DEFAULT '',
                    sandbox_id TEXT NOT NULL DEFAULT '',
                    worker_id TEXT NOT NULL DEFAULT '',
                    lease_expires_at TEXT,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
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
                ("worker_id", "TEXT NOT NULL DEFAULT ''"),
                ("lease_expires_at", "TEXT"),
                ("attempt_count", "INTEGER NOT NULL DEFAULT 0"),
                ("parent_run_id", "TEXT"),
                ("is_fanout_parent", "INTEGER NOT NULL DEFAULT 0"),
                ("subtask_ids_json", "TEXT"),
                ("max_subtasks", "INTEGER NOT NULL DEFAULT 2"),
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

    def _init_postgres_schema(self) -> None:
        text = self._text
        with self._engine.begin() as conn:
            conn.execute(
                text(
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
                        parent_run_id TEXT,
                        is_fanout_parent INTEGER NOT NULL DEFAULT 0,
                        subtask_ids_json TEXT,
                        max_subtasks INTEGER NOT NULL DEFAULT 2,
                        sandbox_driver TEXT NOT NULL DEFAULT '',
                        sandbox_id TEXT NOT NULL DEFAULT '',
                        worker_id TEXT NOT NULL DEFAULT '',
                        lease_expires_at TEXT,
                        attempt_count INTEGER NOT NULL DEFAULT 0,
                        cache_hit INTEGER,
                        startup_ms DOUBLE PRECISION,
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
            )
            conn.execute(text("ALTER TABLE runs ADD COLUMN IF NOT EXISTS parent_run_id TEXT"))
            conn.execute(text("ALTER TABLE runs ADD COLUMN IF NOT EXISTS is_fanout_parent INTEGER NOT NULL DEFAULT 0"))
            conn.execute(text("ALTER TABLE runs ADD COLUMN IF NOT EXISTS subtask_ids_json TEXT"))
            conn.execute(text("ALTER TABLE runs ADD COLUMN IF NOT EXISTS max_subtasks INTEGER NOT NULL DEFAULT 2"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_runs_created_at ON runs(created_at DESC)"))
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        seq BIGSERIAL PRIMARY KEY,
                        id TEXT UNIQUE NOT NULL,
                        run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                        type TEXT NOT NULL,
                        phase TEXT NOT NULL,
                        timestamp TEXT NOT NULL,
                        payload_json TEXT NOT NULL
                    )
                    """
                )
            )
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_events_run_seq ON events(run_id, seq)"))
            conn.execute(
                text(
                    """
                    CREATE TABLE IF NOT EXISTS tool_audits (
                        seq BIGSERIAL PRIMARY KEY,
                        id TEXT UNIQUE NOT NULL,
                        run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                        role TEXT NOT NULL,
                        tool_name TEXT NOT NULL,
                        arguments_json TEXT NOT NULL,
                        allowed INTEGER NOT NULL,
                        ok INTEGER NOT NULL,
                        duration_ms DOUBLE PRECISION NOT NULL,
                        summary TEXT NOT NULL,
                        timestamp TEXT NOT NULL
                    )
                    """
                )
            )
            conn.execute(text("CREATE INDEX IF NOT EXISTS idx_tool_audits_run_seq ON tool_audits(run_id, seq)"))

    # ------------------------------------------------------------------
    # Runs CRUD
    # ------------------------------------------------------------------
    def save_run(self, run: AgentRun) -> None:
        review_json = None
        if run.review_report is not None:
            data = (
                run.review_report.model_dump()
                if hasattr(run.review_report, "model_dump")
                else run.review_report.dict()
            )
            review_json = json.dumps(data)

        params = {
            "id": run.id,
            "title": run.title,
            "repo_url": run.repo_url,
            "prompt": run.prompt,
            "test_command": run.test_command,
            "branch": run.branch,
            "status": run.status.value,
            "phase": run.phase.value,
            "iteration": run.iteration,
            "max_iterations": run.max_iterations,
            "require_approval": int(run.require_approval),
            "parent_run_id": run.parent_run_id,
            "is_fanout_parent": int(run.is_fanout_parent),
            "subtask_ids_json": json.dumps(run.subtask_ids),
            "max_subtasks": run.max_subtasks,
            "sandbox_driver": run.sandbox_driver,
            "sandbox_id": run.sandbox_id,
            "worker_id": run.worker_id,
            "lease_expires_at": run.lease_expires_at,
            "attempt_count": run.attempt_count,
            "cache_hit": None if run.cache_hit is None else int(run.cache_hit),
            "startup_ms": run.startup_ms,
            "tests_passed": None if run.tests_passed is None else int(run.tests_passed),
            "patch_diff": run.patch_diff,
            "files_changed": run.files_changed,
            "lines_added": run.lines_added,
            "lines_removed": run.lines_removed,
            "review_status": run.review_status,
            "review_report_json": review_json,
            "role_states_json": json.dumps(run.role_states),
            "error": run.error,
            "created_at": run.created_at,
            "started_at": run.started_at,
            "completed_at": run.completed_at,
        }

        if self._is_postgres:
            sql = self._text(
                """
                INSERT INTO runs (
                    id, title, repo_url, prompt, test_command, branch,
                    status, phase, iteration, max_iterations, require_approval,
                    parent_run_id, is_fanout_parent, subtask_ids_json, max_subtasks,
                    sandbox_driver, sandbox_id, worker_id, lease_expires_at, attempt_count,
                    cache_hit, startup_ms, tests_passed,
                    patch_diff, files_changed, lines_added, lines_removed,
                    review_status, review_report_json, role_states_json,
                    error, created_at, started_at, completed_at
                ) VALUES (
                    :id, :title, :repo_url, :prompt, :test_command, :branch,
                    :status, :phase, :iteration, :max_iterations, :require_approval,
                    :parent_run_id, :is_fanout_parent, :subtask_ids_json, :max_subtasks,
                    :sandbox_driver, :sandbox_id, :worker_id, :lease_expires_at, :attempt_count,
                    :cache_hit, :startup_ms, :tests_passed,
                    :patch_diff, :files_changed, :lines_added, :lines_removed,
                    :review_status, :review_report_json, :role_states_json,
                    :error, :created_at, :started_at, :completed_at
                )
                ON CONFLICT (id) DO UPDATE SET
                    status = EXCLUDED.status,
                    phase = EXCLUDED.phase,
                    iteration = EXCLUDED.iteration,
                    subtask_ids_json = EXCLUDED.subtask_ids_json,
                    sandbox_driver = EXCLUDED.sandbox_driver,
                    sandbox_id = EXCLUDED.sandbox_id,
                    worker_id = EXCLUDED.worker_id,
                    lease_expires_at = EXCLUDED.lease_expires_at,
                    attempt_count = EXCLUDED.attempt_count,
                    cache_hit = EXCLUDED.cache_hit,
                    startup_ms = EXCLUDED.startup_ms,
                    tests_passed = EXCLUDED.tests_passed,
                    patch_diff = EXCLUDED.patch_diff,
                    files_changed = EXCLUDED.files_changed,
                    lines_added = EXCLUDED.lines_added,
                    lines_removed = EXCLUDED.lines_removed,
                    review_status = EXCLUDED.review_status,
                    review_report_json = EXCLUDED.review_report_json,
                    role_states_json = EXCLUDED.role_states_json,
                    error = EXCLUDED.error,
                    started_at = EXCLUDED.started_at,
                    completed_at = EXCLUDED.completed_at
                """
            )
            with self._engine.begin() as conn:
                conn.execute(sql, params)
            return

        with self._lock, self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO runs (
                    id, title, repo_url, prompt, test_command, branch,
                    status, phase, iteration, max_iterations, require_approval,
                    parent_run_id, is_fanout_parent, subtask_ids_json, max_subtasks,
                    sandbox_driver, sandbox_id, worker_id, lease_expires_at, attempt_count,
                    cache_hit, startup_ms, tests_passed,
                    patch_diff, files_changed, lines_added, lines_removed,
                    review_status, review_report_json, role_states_json,
                    error, created_at, started_at, completed_at
                ) VALUES (
                    :id, :title, :repo_url, :prompt, :test_command, :branch,
                    :status, :phase, :iteration, :max_iterations, :require_approval,
                    :parent_run_id, :is_fanout_parent, :subtask_ids_json, :max_subtasks,
                    :sandbox_driver, :sandbox_id, :worker_id, :lease_expires_at, :attempt_count,
                    :cache_hit, :startup_ms, :tests_passed,
                    :patch_diff, :files_changed, :lines_added, :lines_removed,
                    :review_status, :review_report_json, :role_states_json,
                    :error, :created_at, :started_at, :completed_at
                )
                """,
                params,
            )
            conn.commit()

    def get_run(self, run_id: str) -> Optional[AgentRun]:
        if self._is_postgres:
            with self._engine.connect() as conn:
                row = conn.execute(
                    self._text("SELECT * FROM runs WHERE id = :id"), {"id": run_id}
                ).mappings().first()
                return self._row_to_run(row) if row else None

        with self._lock, self._connect_sqlite() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row else None

    def list_runs(self, limit: int = 100) -> list[AgentRun]:
        if self._is_postgres:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    self._text("SELECT * FROM runs ORDER BY created_at DESC LIMIT :limit"),
                    {"limit": limit},
                ).mappings().all()
                return [self._row_to_run(r) for r in rows]

        with self._lock, self._connect_sqlite() as conn:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [self._row_to_run(row) for row in rows]

    def count_active_and_queued(self) -> tuple[int, int]:
        if self._is_postgres:
            with self._engine.connect() as conn:
                row = conn.execute(
                    self._text(
                        """
                        SELECT
                            COALESCE(SUM(CASE WHEN status = 'running' THEN 1 ELSE 0 END), 0) AS active_cnt,
                            COALESCE(SUM(CASE WHEN status = 'queued' THEN 1 ELSE 0 END), 0) AS queued_cnt
                        FROM runs
                        """
                    )
                ).mappings().first()
                return (int(row["active_cnt"]), int(row["queued_cnt"])) if row else (0, 0)

        with self._lock, self._connect_sqlite() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN status = 'running' THEN 1 ELSE 0 END), 0) AS active_cnt,
                    COALESCE(SUM(CASE WHEN status = 'queued' THEN 1 ELSE 0 END), 0) AS queued_cnt
                FROM runs
                """
            ).fetchone()
            return (int(row["active_cnt"]), int(row["queued_cnt"])) if row else (0, 0)

    # ------------------------------------------------------------------
    # Distributed Execution Leases & Crash Recovery
    # ------------------------------------------------------------------
    def claim_run(self, run_id: str, worker_id: str, lease_ttl_seconds: int = 45) -> Optional[AgentRun]:
        """Atomically claim a queued run for execution by a specific worker."""
        lease_until = _future_iso(lease_ttl_seconds)
        now = utc_now_iso()

        if self._is_postgres:
            with self._engine.begin() as conn:
                row = conn.execute(
                    self._text(
                        """
                        UPDATE runs
                        SET status = 'running',
                            phase = 'PROVISIONING',
                            worker_id = :worker_id,
                            lease_expires_at = :lease_until,
                            attempt_count = attempt_count + 1,
                            started_at = COALESCE(started_at, :now)
                        WHERE id = :id AND status = 'queued'
                        RETURNING *
                        """
                    ),
                    {"id": run_id, "worker_id": worker_id, "lease_until": lease_until, "now": now},
                ).mappings().first()
                return self._row_to_run(row) if row else None

        with self._lock, self._connect_sqlite() as conn:
            cur = conn.execute(
                """
                UPDATE runs
                SET status = 'running',
                    phase = 'PROVISIONING',
                    worker_id = ?,
                    lease_expires_at = ?,
                    attempt_count = attempt_count + 1,
                    started_at = COALESCE(started_at, ?)
                WHERE id = ? AND status = 'queued'
                """,
                (worker_id, lease_until, now, run_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
            return self._row_to_run(row) if row else None

    def renew_lease(self, run_id: str, worker_id: str, lease_ttl_seconds: int = 45) -> bool:
        """Extend the active execution lease while the worker is healthy."""
        lease_until = _future_iso(lease_ttl_seconds)
        if self._is_postgres:
            with self._engine.begin() as conn:
                res = conn.execute(
                    self._text(
                        """
                        UPDATE runs
                        SET lease_expires_at = :lease_until
                        WHERE id = :id AND worker_id = :worker_id AND status = 'running'
                        """
                    ),
                    {"id": run_id, "worker_id": worker_id, "lease_until": lease_until},
                )
                return bool(res.rowcount and res.rowcount > 0)

        with self._lock, self._connect_sqlite() as conn:
            cur = conn.execute(
                """
                UPDATE runs
                SET lease_expires_at = ?
                WHERE id = ? AND worker_id = ? AND status = 'running'
                """,
                (lease_until, run_id, worker_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def release_lease(self, run_id: str) -> None:
        if self._is_postgres:
            with self._engine.begin() as conn:
                conn.execute(
                    self._text("UPDATE runs SET lease_expires_at = NULL WHERE id = :id"),
                    {"id": run_id},
                )
            return

        with self._lock, self._connect_sqlite() as conn:
            conn.execute("UPDATE runs SET lease_expires_at = NULL WHERE id = ?", (run_id,))
            conn.commit()

    def reclaim_stale_runs(self, max_attempts: int = 2) -> list[str]:
        """Recover runs whose worker crashed (lease expired). Returns re-queued run IDs."""
        now = utc_now_iso()
        requeued: list[str] = []

        if self._is_postgres:
            with self._engine.begin() as conn:
                rows = conn.execute(
                    self._text(
                        """
                        SELECT id, attempt_count FROM runs
                        WHERE status = 'running'
                          AND lease_expires_at IS NOT NULL
                          AND lease_expires_at < :now
                        FOR UPDATE SKIP LOCKED
                        """
                    ),
                    {"now": now},
                ).mappings().all()
                for row in rows:
                    rid = row["id"]
                    if int(row["attempt_count"]) < max_attempts:
                        conn.execute(
                            self._text(
                                """
                                UPDATE runs
                                SET status = 'queued', phase = 'QUEUED', lease_expires_at = NULL
                                WHERE id = :id
                                """
                            ),
                            {"id": rid},
                        )
                        requeued.append(rid)
                    else:
                        conn.execute(
                            self._text(
                                """
                                UPDATE runs
                                SET status = 'failed', phase = 'FAILED', lease_expires_at = NULL,
                                    error = 'Worker lease expired after max recovery attempts.',
                                    completed_at = :now
                                WHERE id = :id
                                """
                            ),
                            {"id": rid, "now": now},
                        )
            return requeued

        with self._lock, self._connect_sqlite() as conn:
            rows = conn.execute(
                """
                SELECT id, attempt_count FROM runs
                WHERE status = 'running'
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at < ?
                """,
                (now,),
            ).fetchall()
            for row in rows:
                rid = row["id"]
                if int(row["attempt_count"]) < max_attempts:
                    conn.execute(
                        """
                        UPDATE runs
                        SET status = 'queued', phase = 'QUEUED', lease_expires_at = NULL
                        WHERE id = ?
                        """,
                        (rid,),
                    )
                    requeued.append(rid)
                else:
                    conn.execute(
                        """
                        UPDATE runs
                        SET status = 'failed', phase = 'FAILED', lease_expires_at = NULL,
                            error = 'Worker lease expired after max recovery attempts.',
                            completed_at = ?
                        WHERE id = ?
                        """,
                        (now, rid),
                    )
            conn.commit()
            return requeued

    def clear_finished_runs(self) -> list[str]:
        """Delete all non-active runs, their events, and tool audits; return deleted run IDs."""
        if self._is_postgres:
            with self._engine.begin() as conn:
                rows = conn.execute(
                    self._text("SELECT id FROM runs WHERE status NOT IN ('queued', 'running')")
                ).mappings().all()
                ids = [r["id"] for r in rows]
                if not ids:
                    return []
                conn.execute(
                    self._text("DELETE FROM runs WHERE status NOT IN ('queued', 'running')")
                )
                return ids

        with self._lock, self._connect_sqlite() as conn:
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

    # ------------------------------------------------------------------
    # Events & Tool Audits
    # ------------------------------------------------------------------
    def save_event(self, event: StreamEvent) -> None:
        params = {
            "id": event.id,
            "run_id": event.run_id,
            "type": event.type.value,
            "phase": event.phase.value,
            "timestamp": event.timestamp,
            "payload_json": json.dumps(event.payload),
        }
        if self._is_postgres:
            with self._engine.begin() as conn:
                conn.execute(
                    self._text(
                        """
                        INSERT INTO events (id, run_id, type, phase, timestamp, payload_json)
                        VALUES (:id, :run_id, :type, :phase, :timestamp, :payload_json)
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    params,
                )
            return

        with self._lock, self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO events (id, run_id, type, phase, timestamp, payload_json)
                VALUES (:id, :run_id, :type, :phase, :timestamp, :payload_json)
                """,
                params,
            )
            conn.commit()

    def list_events(self, run_id: str) -> list[StreamEvent]:
        if self._is_postgres:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    self._text("SELECT * FROM events WHERE run_id = :run_id ORDER BY seq ASC"),
                    {"run_id": run_id},
                ).mappings().all()
        else:
            with self._lock, self._connect_sqlite() as conn:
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
        params = {
            "id": record.id,
            "run_id": record.run_id,
            "role": record.role.value,
            "tool_name": record.tool_name,
            "arguments_json": json.dumps(record.arguments),
            "allowed": int(record.allowed),
            "ok": int(record.ok),
            "duration_ms": record.duration_ms,
            "summary": record.summary,
            "timestamp": record.timestamp,
        }
        if self._is_postgres:
            with self._engine.begin() as conn:
                conn.execute(
                    self._text(
                        """
                        INSERT INTO tool_audits (
                            id, run_id, role, tool_name, arguments_json,
                            allowed, ok, duration_ms, summary, timestamp
                        ) VALUES (
                            :id, :run_id, :role, :tool_name, :arguments_json,
                            :allowed, :ok, :duration_ms, :summary, :timestamp
                        )
                        ON CONFLICT (id) DO NOTHING
                        """
                    ),
                    params,
                )
            return

        with self._lock, self._connect_sqlite() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO tool_audits (
                    id, run_id, role, tool_name, arguments_json,
                    allowed, ok, duration_ms, summary, timestamp
                ) VALUES (
                    :id, :run_id, :role, :tool_name, :arguments_json,
                    :allowed, :ok, :duration_ms, :summary, :timestamp
                )
                """,
                params,
            )
            conn.commit()

    def list_tool_audits(self, run_id: str) -> list[ToolAuditRecord]:
        if self._is_postgres:
            with self._engine.connect() as conn:
                rows = conn.execute(
                    self._text("SELECT * FROM tool_audits WHERE run_id = :run_id ORDER BY seq ASC"),
                    {"run_id": run_id},
                ).mappings().all()
        else:
            with self._lock, self._connect_sqlite() as conn:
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
    def _row_to_run(row: Mapping[str, Any] | sqlite3.Row) -> AgentRun:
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
            parent_run_id=row["parent_run_id"] if "parent_run_id" in row.keys() else None,
            is_fanout_parent=bool(row["is_fanout_parent"]) if "is_fanout_parent" in row.keys() else False,
            subtask_ids=json.loads(row["subtask_ids_json"]) if ("subtask_ids_json" in row.keys() and row["subtask_ids_json"]) else [],
            max_subtasks=int(row["max_subtasks"] or 2) if "max_subtasks" in row.keys() else 2,
            sandbox_driver=row["sandbox_driver"],
            sandbox_id=row["sandbox_id"],
            worker_id=row["worker_id"] or "",
            lease_expires_at=row["lease_expires_at"],
            attempt_count=int(row["attempt_count"] or 0),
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
