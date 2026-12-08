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
  const [approving, setApproving] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const refreshState = useCallback(async () => {
    try {
      const [m, r] = await Promise.all([api.getMetrics(), api.listRuns()]);
      setMetrics(m);
      setRuns(r);
      setErrorBanner(null);
      if (!selectedId && r.length > 0) {
        setSelectedId(r[0].id);
      }
    } catch (err) {
      setErrorBanner(
        err instanceof Error ? err.message : "Unable to connect to backend API."
      );
    }
  }, [selectedId]);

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

  const tabs: { key: TabKey; label: string; icon: React.ElementType }[] = [
    { key: "trace", label: "Execution Trace", icon: Activity },
    { key: "reasoning", label: "Reasoning", icon: Brain },
    { key: "terminal", label: "Terminal", icon: Terminal },
    { key: "diff", label: "Changes", icon: GitCompare },
    { key: "review", label: "Review & Audit", icon: ShieldCheck },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-950 text-slate-100">
      <header className="border-b border-slate-800 bg-slate-950/90 backdrop-blur px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse" />
            <h1 className="text-lg font-bold tracking-tight text-white">
              Cloud-Native AI Coding Harness
            </h1>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-cyan-950 text-cyan-300 border border-cyan-800/60">
              4-Agent Control Plane
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Analyst → Coder → Tester → Reviewer • Permissioned Tool Registry • Human Approval Gate • Isolated Docker Sandboxes
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            onClick={refreshState}
            title="Refresh"
            className="p-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-800 text-slate-300"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-sm font-medium rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-100"
          >
            <Plus className="w-4 h-4" />
            New Task
          </button>
          <button
            onClick={handleLaunchDemoBatch}
            disabled={launchingBatch}
            className="inline-flex items-center gap-2 px-4 py-2 text-sm font-semibold rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 disabled:opacity-50"
          >
            <Rocket className="w-4 h-4" />
            {launchingBatch ? "Launching 5 Agents..." : "Launch 5 Concurrent Agents"}
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="mx-6 mt-4 px-4 py-2.5 rounded-lg bg-rose-950/70 border border-rose-800 text-rose-200 text-xs font-mono">
          Backend connection error: {errorBanner}
        </div>
      )}

      <section className="px-6 pt-4">
        <MetricsBar metrics={metrics} />
      </section>

      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-4 p-6 min-h-0">
        <aside className="lg:col-span-4 bg-slate-900/60 border border-slate-800 rounded-2xl flex flex-col overflow-hidden min-h-[500px]">
          <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Agent Runs ({runs.length})
            </h2>
            <span className="text-[11px] font-mono text-slate-500">Live Stream</span>
          </div>
          <AgentList
            runs={runs}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onCancel={handleCancelRun}
          />
        </aside>

        <section className="lg:col-span-8 bg-slate-900/60 border border-slate-800 rounded-2xl flex flex-col overflow-hidden min-h-[500px]">
          {selectedRun ? (
            <>
              <div className="px-5 py-3.5 border-b border-slate-800 flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold text-white truncate">
                    {selectedRun.title}
                  </h2>
                  <p className="text-xs text-slate-400 truncate mt-0.5">
                    {selectedRun.repo_url} • Sandbox: {selectedRun.sandbox_id || "pending"} • Iteration{" "}
                    {selectedRun.iteration}/{selectedRun.max_iterations}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1 bg-slate-950 p-1 rounded-xl border border-slate-800">
                  {tabs.map((tab) => {
                    const Icon = tab.icon;
                    const active = activeTab === tab.key;
                    return (
                      <button
                        key={tab.key}
                        onClick={() => setActiveTab(tab.key)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                          active
                            ? "bg-slate-800 text-cyan-300"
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

              {/* 4-Role Agent Activity Pipeline */}
              <div className="px-5 py-2.5 bg-slate-950/60 border-b border-slate-800 flex flex-wrap items-center gap-3 text-xs">
                {ROLE_PIPELINE.map((role) => {
                  const st = selectedRun.role_states?.[role.key] || "pending";
                  return (
                    <div key={role.key} className="inline-flex items-center gap-1.5">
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

              {/* Human-in-the-Loop Approval Gate Banner */}
              {selectedRun.status === "awaiting_approval" && (
                <div className="px-5 py-3 bg-amber-950/40 border-b border-amber-800/70 flex flex-wrap items-center justify-between gap-3">
                  <div className="text-xs text-amber-200">
                    <span className="font-semibold">Awaiting Human Approval:</span> Tests passed and
                    Review Agent returned{" "}
                    <span className="font-mono font-semibold text-emerald-300">
                      {selectedRun.review_status || "ACCEPTED"}
                    </span>
                    . Inspect the diff and review findings before approving patch delivery.
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      disabled={approving}
                      onClick={() => handleReject(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium bg-rose-950 hover:bg-rose-900 text-rose-200 border border-rose-800 disabled:opacity-50"
                    >
                      <X className="w-3.5 h-3.5" />
                      Reject
                    </button>
                    <button
                      disabled={approving}
                      onClick={() => handleApprove(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-500 hover:bg-emerald-400 text-slate-950 disabled:opacity-50"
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
                {activeTab === "terminal" && <TerminalPanel events={events} />}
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
              <Rocket className="w-10 h-10 text-cyan-400/70 mb-3" />
              <h3 className="text-base font-semibold text-slate-200">
                4-Agent Autonomous Coding Harness Ready
              </h3>
              <p className="text-sm text-slate-500 max-w-md mt-1">
                Click <span className="text-cyan-400">Launch 5 Concurrent Agents</span> to watch
                Analyst, Coder, Tester, and Review agents execute in isolated Docker sandboxes.
              </p>
            </div>
          )}
        </section>
      </main>

      <LaunchModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSubmit={handleCreateTask}
      />
    </div>
  );
}
