import { AgentRun, HarnessMetrics, StreamEvent, TaskCreatePayload } from "./types";

export const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) || "http://localhost:8000";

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
  getRun: (id: string) => jsonFetch<AgentRun>(`/api/runs/${id}`),
  getRunEvents: (id: string) => jsonFetch<StreamEvent[]>(`/api/runs/${id}/events`),
  createRun: (payload: TaskCreatePayload) =>
    jsonFetch<AgentRun>("/api/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  launchDemoFive: () =>
    jsonFetch<AgentRun[]>("/api/demo/launch-5-agents", { method: "POST" }),
  cancelRun: (id: string) =>
    jsonFetch<{ cancelled: boolean }>(`/api/runs/${id}/cancel`, { method: "POST" }),
  patchDownloadUrl: (id: string) => `${API_BASE}/api/runs/${id}/patch`,
  globalStreamUrl: () => `${API_BASE}/api/stream`,
  runStreamUrl: (id: string) => `${API_BASE}/api/runs/${id}/stream`,
};
