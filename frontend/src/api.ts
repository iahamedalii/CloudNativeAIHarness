import {
  AgentRun,
  HarnessMetrics,
  StreamEvent,
  TaskCreatePayload,
  ToolAuditRecord,
} from "./types";

const rawApiBase = import.meta.env.VITE_API_BASE as string | undefined;
export const API_BASE =
  rawApiBase !== undefined
    ? rawApiBase
    : window.location.port === "5173"
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : "";

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getMetrics: () => jsonFetch<HarnessMetrics>("/api/metrics"),
  listRuns: () => jsonFetch<AgentRun[]>("/api/runs"),
  clearRuns: () => jsonFetch<{ deleted: number }>("/api/runs", { method: "DELETE" }),
  getRun: (id: string) => jsonFetch<AgentRun>(`/api/runs/${id}`),
  getRunEvents: (id: string) => jsonFetch<StreamEvent[]>(`/api/runs/${id}/events`),
  getRunTools: (id: string) => jsonFetch<ToolAuditRecord[]>(`/api/runs/${id}/tools`),
  createRun: (payload: TaskCreatePayload) =>
    jsonFetch<AgentRun>("/api/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  uploadZipRun: async (formData: FormData): Promise<AgentRun> => {
    const res = await fetch(`${API_BASE}/api/runs/upload`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const body = await res.text();
      throw new Error(`API ${res.status}: ${body}`);
    }
    return res.json() as Promise<AgentRun>;
  },
  launchDemoAgents: (count?: number) =>
    jsonFetch<AgentRun[]>(
      count ? `/api/demo/launch-agents?count=${count}` : "/api/demo/launch-agents",
      { method: "POST" }
    ),
  approveRun: (id: string) =>
    jsonFetch<AgentRun>(`/api/runs/${id}/approve`, { method: "POST" }),
  rejectRun: (id: string, reason = "Rejected by user during review.") =>
    jsonFetch<AgentRun>(`/api/runs/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  cancelRun: (id: string) =>
    jsonFetch<{ cancelled: boolean }>(`/api/runs/${id}/cancel`, { method: "POST" }),
  patchDownloadUrl: (id: string) => `${API_BASE}/api/runs/${id}/patch`,
  zipDownloadUrl: (id: string) => `${API_BASE}/api/runs/${id}/artifacts/zip`,
  reportDownloadUrl: (id: string) => `${API_BASE}/api/runs/${id}/artifacts/report`,
  globalStreamUrl: () => `${API_BASE}/api/stream`,
  runStreamUrl: (id: string) => `${API_BASE}/api/runs/${id}/stream`,
};
