"""Pydantic domain models for runs, tasks, metrics, and streaming events."""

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
    COMPLETED = "completed"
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
    PATCH_DELIVERY = "PATCH_DELIVERY"
    DONE = "DONE"
    FAILED = "FAILED"


class EventType(str, Enum):
    RUN_STATUS = "run_status"
    STARTUP_METRICS = "startup_metrics"
    TRACE = "trace"
    REASONING = "reasoning"
    TERMINAL = "terminal"
    DIFF = "diff"


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=140, description="Short task label")
    repo_url: str = Field(
        default="sample://local",
        description="Git URL (https://...) or 'sample://local' for the bundled sample repository",
    )
    prompt: str = Field(..., min_length=3, description="Issue or feature instructions for the coding agent")
    test_command: str = Field(
        default="python3 -m unittest discover -s tests -v",
        description="Command executed inside the sandbox to validate changes",
    )
    branch: str = Field(default="main", description="Target branch to check out")
    max_iterations: Optional[int] = Field(default=None, ge=1, le=6)


class BatchCreateRequest(BaseModel):
    tasks: list[TaskCreateRequest] = Field(..., description="List of 1-20 tasks to execute concurrently")


class StartupMetrics(BaseModel):
    driver: str
    cache_hit: bool
    repo_prepare_ms: float
    sandbox_boot_ms: float
    total_startup_ms: float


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
    sandbox_driver: str = ""
    sandbox_id: str = ""
    cache_hit: Optional[bool] = None
    startup_ms: Optional[float] = None
    tests_passed: Optional[bool] = None
    patch_diff: str = ""
    files_changed: int = 0
    lines_added: int = 0
    lines_removed: int = 0
    error: Optional[str] = None
    created_at: str = Field(default_factory=utc_now_iso)
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class HarnessMetrics(BaseModel):
    max_concurrent_agents: int
    active_agents: int
    queued_tasks: int
    completed_runs: int
    failed_runs: int
    total_runs: int
    avg_startup_ms: float
    under_5s_rate: float
    cache_hit_rate: float
    sandbox_driver: str
    llm_provider: str
