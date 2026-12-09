"""Pydantic domain models for runs, 4 specialized agent roles, fan-out subtasks, tool audit logs, workers, and SSE events."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentPhase(str, Enum):
    QUEUED = "QUEUED"
    PROVISIONING = "PROVISIONING"
    ANALYZING = "ANALYZING"
    PLANNING = "PLANNING"
    CODING = "CODING"
    TESTING = "TESTING"
    SELF_HEALING = "SELF_HEALING"
    REVIEWING = "REVIEWING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PATCH_DELIVERY = "PATCH_DELIVERY"
    DONE = "DONE"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class AgentRole(str, Enum):
    REPOSITORY_ANALYST = "REPOSITORY_ANALYST"
    CODING_AGENT = "CODING_AGENT"
    TESTING_AGENT = "TESTING_AGENT"
    REVIEW_AGENT = "REVIEW_AGENT"


class EventType(str, Enum):
    RUN_STATUS = "run_status"
    STARTUP_METRICS = "startup_metrics"
    TRACE = "trace"
    REASONING = "reasoning"
    TERMINAL = "terminal"
    DIFF = "diff"
    REVIEW = "review"
    TOOL_AUDIT = "tool_audit"


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=140, description="Short task label")
    repo_url: str = Field(
        default="sample://local",
        description="Git URL (https://...) or 'sample://local' for the bundled sample repository",
    )
    prompt: str = Field(..., min_length=3, description="Issue or feature instructions for the coding agent")
    test_command: str = Field(
        default="",
        description="Optional test command(s) chained with &&; leave blank to auto-detect from repository",
    )
    branch: str = Field(default="main", description="Target branch to check out")
    max_iterations: Optional[int] = Field(default=None, ge=1, le=6)
    require_approval: bool = Field(
        default=True,
        description="Pause in AWAITING_APPROVAL after Review Agent so the user approves before final delivery",
    )
    fanout: bool = Field(
        default=False,
        description="Decompose this task into 2-3 parallel subtasks executed concurrently across workers",
    )
    max_subtasks: int = Field(
        default=2,
        ge=2,
        le=3,
        description="Maximum parallel subtasks when fanout=True (capped at 3)",
    )


class BatchCreateRequest(BaseModel):
    tasks: list[TaskCreateRequest] = Field(..., description="List of 1-20 tasks to execute concurrently")


class RejectRequest(BaseModel):
    reason: str = Field(default="Rejected by user during review.")


class ToolAuditRecord(BaseModel):
    id: str
    run_id: str
    role: AgentRole
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    allowed: bool = True
    ok: bool = True
    duration_ms: float = 0.0
    summary: str = ""
    timestamp: str = Field(default_factory=utc_now_iso)


class ReviewReport(BaseModel):
    status: str = "ACCEPTED"  # ACCEPTED | NEEDS_REVISION
    summary: str = ""
    findings: list[str] = Field(default_factory=list)
    security_notes: list[str] = Field(default_factory=list)
    recommendation: str = "Ready for user approval."


class StreamEvent(BaseModel):
    id: str
    run_id: str
    type: EventType
    phase: AgentPhase
    timestamp: str = Field(default_factory=utc_now_iso)
    payload: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        if hasattr(self, "model_dump"):
            return self.model_dump(mode="json")  # type: ignore[attr-defined]
        raw = self.dict()
        raw["type"] = self.type.value
        raw["phase"] = self.phase.value
        return raw


class AgentRun(BaseModel):
    id: str
    title: str
    repo_url: str
    prompt: str
    test_command: str
    branch: str
    status: RunStatus = RunStatus.QUEUED
    phase: AgentPhase = AgentPhase.QUEUED
    iteration: int = 0
    max_iterations: int = 3
    require_approval: bool = True
    parent_run_id: Optional[str] = None
    is_fanout_parent: bool = False
    subtask_ids: list[str] = Field(default_factory=list)
    max_subtasks: int = 2
    sandbox_driver: str = ""
    sandbox_id: str = ""
    worker_id: str = ""
    lease_expires_at: Optional[str] = None
    attempt_count: int = 0
    cache_hit: Optional[bool] = None
    startup_ms: Optional[float] = None
    tests_passed: Optional[bool] = None
    patch_diff: str = ""
    files_changed: int = 0
    lines_added: int = 0
    lines_removed: int = 0
    review_status: str = ""
    review_report: Optional[ReviewReport] = None
    role_states: dict[str, str] = Field(
        default_factory=lambda: {
            "REPOSITORY_ANALYST": "pending",
            "CODING_AGENT": "pending",
            "TESTING_AGENT": "pending",
            "REVIEW_AGENT": "pending",
        }
    )
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class WorkerInfo(BaseModel):
    worker_id: str
    active_runs: int = 0
    concurrency: int = 1
    sandbox_driver: str = "docker"
    last_seen: str = Field(default_factory=utc_now_iso)


class HarnessMetrics(BaseModel):
    max_concurrent_agents: int
    active_agents: int
    queued_tasks: int
    awaiting_approval_runs: int
    completed_runs: int
    failed_runs: int
    total_runs: int
    avg_startup_ms: float
    under_5s_rate: float
    cache_hit_rate: float
    sandbox_driver: str
    llm_provider: str
    active_workers: int = 0
    worker_ids: list[str] = Field(default_factory=list)
    database_backend: str = "sqlite"
    queue_backend: str = "memory"
    execution_mode: str = "inline"
