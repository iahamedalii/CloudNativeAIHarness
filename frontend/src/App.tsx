import React, { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Brain,
  Terminal,
  GitCompare,
  ShieldCheck,
  Rocket,
  Plus,
  RefreshCw,
  Trash2,
  Check,
  X,
  CheckCircle2,
  Loader2,
  Circle,
} from "lucide-react";
import { api } from "./api";
import {
  AgentRun,
  HarnessMetrics,
  ReviewReport,
  StreamEvent,
  TaskCreatePayload,
  ToolAuditRecord,
} from "./types";
import { MetricsBar } from "./components/MetricsBar";
import { AgentList } from "./components/AgentList";
import { LaunchModal } from "./components/LaunchModal";
import { TracePanel } from "./components/TracePanel";
import { ReasoningPanel } from "./components/ReasoningPanel";
import { TerminalPanel } from "./components/TerminalPanel";
import { DiffPanel } from "./components/DiffPanel";
import { ReviewPanel } from "./components/ReviewPanel";

type TabKey = "trace" | "reasoning" | "terminal" | "diff" | "review";

const ROLE_PIPELINE: { key: string; label: string }[] = [
  { key: "REPOSITORY_ANALYST", label: "Repository Analyst" },
  { key: "CODING_AGENT", label: "Coding Agent" },
  { key: "TESTING_AGENT", label: "Testing Agent" },
  { key: "REVIEW_AGENT", label: "Review Agent" },
];

export default function App() {
  const [metrics, setMetrics] = useState<HarnessMetrics | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [liveDiff, setLiveDiff] = useState<string>("");
  const [liveReview, setLiveReview] = useState<ReviewReport | null>(null);
  const [toolAudits, setToolAudits] = useState<ToolAuditRecord[]>([]);
  const [activeTab, setActiveTab] = useState<TabKey>("trace");
  const [modalOpen, setModalOpen] = useState(false);
  const [launchingBatch, setLaunchingBatch] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const refreshState = useCallback(async () => {
    try {
      const [m, r] = await Promise.all([api.getMetrics(), api.listRuns()]);
      setMetrics(m);
      setRuns(r);
      setErrorBanner(null);
      if (r.length === 0) {
        setSelectedId(null);
      } else if (!selectedId || !r.some((item) => item.id === selectedId)) {
        setSelectedId(r[0].id);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Unable to connect to backend API."
      );
    }
  }, [selectedId]);

  const handleManualRefresh = async () => {
    setRefreshing(true);
    try {
      await refreshState();
      if (selectedId) {
        const [evs, audits] = await Promise.all([
          api.getRunEvents(selectedId).catch(() => []),
          api.getRunTools(selectedId).catch(() => []),
        ]);
        setEvents(evs);
        setToolAudits(audits);
      }
    } finally {
      setTimeout(() => setRefreshing(false), 300);
    }
  };

  const handleClearHistory = async () => {
    setClearing(true);
    try {
      await api.clearRuns();
      setEvents([]);
      setLiveDiff("");
      setLiveReview(null);
      setToolAudits([]);
      setSelectedId(null);
      await refreshState();
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to clear history.");
    } finally {
      setClearing(false);
    }
  };

  useEffect(() => {
    refreshState();
    const timer = setInterval(refreshState, 2000);
    return () => clearInterval(timer);
  }, [refreshState]);

  useEffect(() => {
    if (!selectedId) {
      setEvents([]);
      setLiveDiff("");
      setLiveReview(null);
      setToolAudits([]);
      return;
    }

    let cancelled = false;
    setEvents([]);
    setLiveDiff("");
    setLiveReview(null);

    api
      .getRunTools(selectedId)
      .then((audits) => {
        if (!cancelled) setToolAudits(audits);
      })
      .catch(() => {});

    const es = new EventSource(api.runStreamUrl(selectedId));
    const eventTypes = [
      "run_status",
      "startup_metrics",
      "trace",
      "reasoning",
      "terminal",
      "diff",
      "review",
      "tool_audit",
    ];

    const handler = (e: MessageEvent) => {
      if (cancelled) return;
      try {
        const parsed = JSON.parse(e.data) as StreamEvent;
        setEvents((prev) => {
          if (prev.some((item) => item.id === parsed.id)) return prev;
          return [...prev, parsed];
        });
        if (parsed.type === "diff" && typeof parsed.payload.diff === "string") {
          setLiveDiff(parsed.payload.diff);
        }
        if (parsed.type === "review") {
          setLiveReview(parsed.payload as unknown as ReviewReport);
        }
        if (parsed.type === "tool_audit") {
          const rec = parsed.payload as unknown as ToolAuditRecord;
          setToolAudits((prev) => (prev.some((x) => x.id === rec.id) ? prev : [...prev, rec]));
        }
        if (parsed.type === "run_status") {
          refreshState();
        }
      } catch {
        // ignore malformed frames
      }
    };

    eventTypes.forEach((t) => es.addEventListener(t, handler));

    return () => {
      cancelled = true;
      es.close();
    };
  }, [selectedId, refreshState]);

  const handleLaunchDemoBatch = async () => {
    setLaunchingBatch(true);
    try {
      const created = await api.launchDemoFive();
      await refreshState();
      if (created.length > 0) {
        setSelectedId(created[0].id);
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : "Failed to launch batch.");
    } finally {
      setLaunchingBatch(false);
    }
  };

  const handleCreateTask = async (payload: TaskCreatePayload) => {
    const created = await api.createRun(payload);
    await refreshState();
    setSelectedId(created.id);
  };

  const handleUploadZip = async (formData: FormData) => {
    const created = await api.uploadZipRun(formData);
    await refreshState();
    setSelectedId(created.id);
  };

  const handleCancelRun = async (id: string) => {
    await api.cancelRun(id);
    await refreshState();
  };

  const handleApprove = async (id: string) => {
    setApproving(true);
    try {
      await api.approveRun(id);
      await refreshState();
    } finally {
      setApproving(false);
    }
  };

  const handleReject = async (id: string) => {
    setApproving(true);
    try {
      await api.rejectRun(id, "Rejected by user after reviewing diff.");
      await refreshState();
    } finally {
      setApproving(false);
    }
  };

  const selectedRun = runs.find((r) => r.id === selectedId) || null;
  const maxAgents = metrics?.max_concurrent_agents ?? 5;

  const tabs: { key: TabKey; label: string; icon: React.ElementType }[] = [
    { key: "trace", label: "Execution Trace", icon: Activity },
    { key: "reasoning", label: "Reasoning", icon: Brain },
    { key: "terminal", label: "Terminal", icon: Terminal },
    { key: "diff", label: "Changes", icon: GitCompare },
    { key: "review", label: "Review & Audit", icon: ShieldCheck },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-950/95 backdrop-blur px-5 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse" />
          <h1 className="text-base font-bold tracking-tight text-white">
            Cloud-Native AI Coding Harness
          </h1>
          <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-cyan-950 text-cyan-300 border border-cyan-800/60">
            {maxAgents}-Agent Control Plane
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleManualRefresh}
            disabled={refreshing}
            title="Refresh state and live events"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300 disabled:opacity-60"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin text-cyan-400" : ""}`} />
            Refresh
          </button>
          <button
            onClick={handleClearHistory}
            disabled={clearing || runs.length === 0}
            title="Clear all finished agent runs from history"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-lg bg-slate-900 hover:bg-rose-950/70 hover:text-rose-300 hover:border-rose-800/70 border border-slate-800 text-slate-300 disabled:opacity-40"
          >
            <Trash2 className="w-3.5 h-3.5" />
            {clearing ? "Clearing..." : "Clear History"}
          </button>
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100"
          >
            <Plus className="w-3.5 h-3.5" />
            New Task
          </button>
          <button
            onClick={handleLaunchDemoBatch}
            disabled={launchingBatch}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 disabled:opacity-50"
          >
            <Rocket className="w-3.5 h-3.5" />
            {launchingBatch ? "Launching..." : "Launch 5 Concurrent Agents"}
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="mx-5 mt-3 px-4 py-2 rounded-lg bg-rose-950/70 border border-rose-800 text-rose-200 text-xs font-mono">
          Backend connection error: {errorBanner}
        </div>
      )}

      {/* Compact Top Metrics Strip */}
      <section className="px-5 pt-3">
        <MetricsBar metrics={metrics} />
      </section>

      {/* Main Workspace: Slim 3-col Sidebar + Roomy 9-col Inspector */}
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-3.5 p-5 pt-3 min-h-0">
        <aside className="lg:col-span-3 bg-slate-900/60 border border-slate-800 rounded-xl flex flex-col overflow-hidden min-h-[540px]">
          <div className="px-3 py-2.5 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Agent Runs ({runs.length})
            </h2>
            <span className="text-[10px] font-mono text-slate-500">Live</span>
          </div>
          <AgentList
            runs={runs}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onCancel={handleCancelRun}
          />
        </aside>

        <section className="lg:col-span-9 bg-slate-900/60 border border-slate-800 rounded-xl flex flex-col overflow-hidden min-h-[540px]">
          {selectedRun ? (
            <>
              {/* Clean Run Header + Single-Row 5-Tab Navigation */}
              <div className="px-4 py-3 border-b border-slate-800 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-white truncate">
                      {selectedRun.title}
                    </h2>
                    <p className="text-[11px] text-slate-400 truncate mt-0.5 font-mono">
                      {selectedRun.repo_url} • worker:{selectedRun.worker_id || "queued"} • sandbox:
                      {selectedRun.sandbox_id || "pending"} • iter {selectedRun.iteration}/
                      {selectedRun.max_iterations}
                    </p>
                  </div>

                  {/* 4-Role Agent Activity Pipeline */}
                  <div className="flex flex-wrap items-center gap-2.5 text-[11px]">
                    {ROLE_PIPELINE.map((role) => {
                      const st = selectedRun.role_states?.[role.key] || "pending";
                      return (
                        <div key={role.key} className="inline-flex items-center gap-1">
                          {st === "completed" && (
                            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                          )}
                          {st === "running" && (
                            <Loader2 className="w-3.5 h-3.5 text-cyan-400 animate-spin" />
                          )}
                          {st !== "completed" && st !== "running" && (
                            <Circle className="w-3.5 h-3.5 text-slate-600" />
                          )}
                          <span
                            className={
                              st === "completed"
                                ? "text-emerald-300 font-medium"
                                : st === "running"
                                ? "text-cyan-300 font-medium"
                                : "text-slate-500"
                            }
                          >
                            {role.label}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Full-Width Single-Row 5-Tab Bar */}
                <div className="flex items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800 overflow-x-auto">
                  {tabs.map((tab) => {
                    const Icon = tab.icon;
                    const active = activeTab === tab.key;
                    return (
                      <button
                        key={tab.key}
                        onClick={() => setActiveTab(tab.key)}
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                          active
                            ? "bg-slate-800 text-cyan-300 shadow-sm"
                            : "text-slate-400 hover:text-slate-200"
                        }`}
                      >
                        <Icon className="w-3.5 h-3.5" />
                        {tab.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Human-in-the-Loop Approval Gate Banner */}
              {selectedRun.status === "awaiting_approval" && (
                <div className="px-4 py-2.5 bg-amber-950/40 border-b border-amber-800/70 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-amber-200">
                    <span className="font-semibold">Awaiting Human Approval:</span> Tests passed and
                    Review Agent returned{" "}
                    <span className="font-mono font-semibold text-emerald-300">
                      {selectedRun.review_status || "ACCEPTED"}
                    </span>
                    .
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      disabled={approving}
                      onClick={() => handleReject(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-950 hover:bg-rose-900 text-rose-200 border border-rose-800 disabled:opacity-50"
                    >
                      <X className="w-3.5 h-3.5" />
                      Reject
                    </button>
                    <button
                      disabled={approving}
                      onClick={() => handleApprove(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-lg text-xs font-semibold bg-emerald-500 hover:bg-emerald-400 text-slate-950 disabled:opacity-50"
                    >
                      <Check className="w-3.5 h-3.5" />
                      Approve & Deliver Patch
                    </button>
                  </div>
                </div>
              )}

              <div className="flex-1 min-h-0 overflow-hidden">
                {activeTab === "trace" && <TracePanel events={events} />}
                {activeTab === "reasoning" && <ReasoningPanel events={events} />}
                {activeTab === "terminal" && (
                  <TerminalPanel run={selectedRun} events={events} />
                )}
                {activeTab === "diff" && <DiffPanel run={selectedRun} liveDiff={liveDiff} />}
                {activeTab === "review" && (
                  <ReviewPanel
                    run={selectedRun}
                    liveReview={liveReview}
                    toolAudits={toolAudits}
                  />
                )}
              </div>
            </>
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center text-slate-400">
              <Rocket className="w-9 h-9 text-cyan-400/70 mb-3" />
              <h3 className="text-sm font-semibold text-slate-200">
                {maxAgents}-Agent Autonomous Coding Harness Ready
              </h3>
              <p className="text-xs text-slate-500 max-w-md mt-1">
                Click <span className="text-cyan-400">Launch 5 Concurrent Agents</span> or{" "}
                <span className="text-slate-300">New Task</span> (GitHub URL or .ZIP upload) to start.
              </p>
            </div>
          )}
        </section>
      </main>

      <LaunchModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSubmit={handleCreateTask}
        onUploadZip={handleUploadZip}
      />
    </div>
  );
}
