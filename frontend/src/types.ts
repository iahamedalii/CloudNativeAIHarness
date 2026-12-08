export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export type AgentPhase =
  | "QUEUED"
  | "PROVISIONING"
  | "ANALYZING"
  | "PLANNING"
  | "CODING"
  | "TESTING"
  | "SELF_HEALING"
  | "PATCH_DELIVERY"
  | "DONE"
  | "FAILED";

export type EventType =
  | "run_status"
  | "startup_metrics"
  | "trace"
  | "reasoning"
  | "terminal"
  | "diff";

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
  sandbox_driver: string;
  sandbox_id: string;
  cache_hit: boolean | null;
  startup_ms: number | null;
  tests_passed: boolean | null;
  patch_diff: string;
  files_changed: number;
  lines_added: number;
  lines_removed: number;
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
  completed_runs: number;
  failed_runs: number;
  total_runs: number;
  avg_startup_ms: number;
  under_5s_rate: number;
  cache_hit_rate: number;
  sandbox_driver: string;
  llm_provider: string;
}

export interface TaskCreatePayload {
  title: string;
  repo_url: string;
  prompt: string;
  test_command: string;
  branch: string;
}
