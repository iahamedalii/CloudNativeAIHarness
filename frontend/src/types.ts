export type RunStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "rejected"
  | "failed"
  | "cancelled";

export type AgentPhase =
  | "QUEUED"
  | "PROVISIONING"
  | "ANALYZING"
  | "PLANNING"
  | "CODING"
  | "TESTING"
  | "SELF_HEALING"
  | "REVIEWING"
  | "AWAITING_APPROVAL"
  | "PATCH_DELIVERY"
  | "DONE"
  | "REJECTED"
  | "FAILED";

export type EventType =
  | "run_status"
  | "startup_metrics"
  | "trace"
  | "reasoning"
  | "terminal"
  | "diff"
  | "review"
  | "tool_audit";

export interface ReviewReport {
  status: "ACCEPTED" | "NEEDS_REVISION" | string;
  summary: string;
  findings: string[];
  security_notes: string[];
  recommendation: string;
}

export interface ToolAuditRecord {
  id: string;
  run_id: string;
  role: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  allowed: boolean;
  ok: boolean;
  duration_ms: number;
  summary: string;
  timestamp: string;
}

export interface AgentRun {
  id: string;
  title: string;
  repo_url: string;
  prompt: string;
  test_command: string;
  branch: string;
  status: RunStatus;
  phase: AgentPhase;
  iteration: number;
  max_iterations: number;
  require_approval: boolean;
  parent_run_id: string | null;
  is_fanout_parent: boolean;
  subtask_ids: string[];
  max_subtasks: number;
  sandbox_driver: string;
  sandbox_id: string;
  worker_id: string;
  lease_expires_at: string | null;
  attempt_count: number;
  cache_hit: boolean | null;
  startup_ms: number | null;
  tests_passed: boolean | null;
  patch_diff: string;
  files_changed: number;
  lines_added: number;
  lines_removed: number;
  review_status: string;
  review_report: ReviewReport | null;
  role_states: Record<string, string>;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface StreamEvent {
  id: string;
  run_id: string;
  type: EventType;
  phase: AgentPhase;
  timestamp: string;
  payload: Record<string, unknown>;
}

export interface HarnessMetrics {
  max_concurrent_agents: number;
  active_agents: number;
  queued_tasks: number;
  awaiting_approval_runs: number;
  completed_runs: number;
  failed_runs: number;
  total_runs: number;
  avg_startup_ms: number;
  under_5s_rate: number;
  cache_hit_rate: number;
  sandbox_driver: string;
  llm_provider: string;
  active_workers: number;
  worker_ids: string[];
  database_backend: string;
  queue_backend: string;
  execution_mode: string;
}

export interface TaskCreatePayload {
  title: string;
  repo_url: string;
  prompt: string;
  test_command: string;
  branch: string;
  require_approval?: boolean;
  fanout?: boolean;
  max_subtasks?: number;
}
