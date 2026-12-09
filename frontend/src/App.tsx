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
  Loader2,
  Sun,
  Moon,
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
type ThemeMode = "light" | "dark";

const ROLE_PIPELINE: { key: string; label: string }[] = [
  { key: "REPOSITORY_ANALYST", label: "Analyst" },
  { key: "CODING_AGENT", label: "Coder" },
  { key: "TESTING_AGENT", label: "Tester" },
  { key: "REVIEW_AGENT", label: "Reviewer" },
];

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => {
    try {
      const saved = localStorage.getItem("harness-theme");
      return saved === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  });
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
  const [justSynced, setJustSynced] = useState(false);
  const [streamKey, setStreamKey] = useState(0);
  const [clearing, setClearing] = useState(false);
  const [approving, setApproving] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    try {
      localStorage.setItem("harness-theme", theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === "light" ? "dark" : "light"));
  };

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
    setJustSynced(false);
    try {
      await refreshState();
      setStreamKey((k) => k + 1);
      if (selectedId) {
        const [evs, audits] = await Promise.all([
          api.getRunEvents(selectedId).catch(() => []),
          api.getRunTools(selectedId).catch(() => []),
        ]);
        setEvents(evs);
        setToolAudits(audits);
      }
      setJustSynced(true);
      setTimeout(() => setJustSynced(false), 1500);
    } finally {
      setTimeout(() => setRefreshing(false), 250);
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
  }, [selectedId, refreshState, streamKey]);

  const maxAgents = metrics?.max_concurrent_agents ?? 5;

  const handleLaunchDemoBatch = async () => {
    setLaunchingBatch(true);
    try {
      const created = await api.launchDemoAgents(maxAgents);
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
  const runIsTerminal =
    selectedRun !== null &&
    ["failed", "cancelled", "rejected", "completed"].includes(selectedRun.status);

  const tabs: { key: TabKey; label: string; icon: React.ElementType }[] = [
    { key: "trace", label: "Execution Trace", icon: Activity },
    { key: "reasoning", label: "Reasoning", icon: Brain },
    { key: "terminal", label: "Terminal", icon: Terminal },
    { key: "diff", label: "Changes", icon: GitCompare },
    { key: "review", label: "Review & Audit", icon: ShieldCheck },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-[#f6f5f1] dark:bg-[#111317] text-[#18181b] dark:text-zinc-100">
      {/* Studio Header with Light/Dark Toggle */}
      <header className="border-b border-[#e4e1d8] dark:border-[#262a32] bg-white dark:bg-[#181a20] px-5 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-500" />
          <h1 className="text-base font-bold tracking-tight text-[#18181b] dark:text-zinc-100">
            Cloud-Native AI Coding Harness
          </h1>
          <span className="text-xs font-mono px-2 py-0.5 rounded-md bg-[#f4f2ec] dark:bg-[#22252d] text-[#57544d] dark:text-zinc-300 border border-[#e4e1d8] dark:border-[#30343f]">
            {maxAgents}-Agent Control Plane
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={toggleTheme}
            title={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md bg-white dark:bg-[#22252d] hover:bg-[#f6f5f1] dark:hover:bg-[#2a2e38] border border-[#dcd8cd] dark:border-[#343844] text-[#3f3d38] dark:text-zinc-200 transition-colors"
          >
            {theme === "light" ? (
              <>
                <Moon className="w-3.5 h-3.5" />
                Dark
              </>
            ) : (
              <>
                <Sun className="w-3.5 h-3.5 text-amber-400" />
                Light
              </>
            )}
          </button>
          <button
            onClick={handleManualRefresh}
            disabled={refreshing}
            title="Refresh state and reconnect live stream"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md bg-white dark:bg-[#22252d] hover:bg-[#f6f5f1] dark:hover:bg-[#2a2e38] border border-[#dcd8cd] dark:border-[#343844] text-[#3f3d38] dark:text-zinc-200 disabled:opacity-60"
          >
            {justSynced ? (
              <Check className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            ) : (
              <RefreshCw
                className={`w-3.5 h-3.5 ${
                  refreshing ? "animate-spin text-blue-600 dark:text-blue-400" : ""
                }`}
              />
            )}
            {refreshing ? "Syncing..." : justSynced ? "Synced" : "Refresh"}
          </button>
          <button
            onClick={handleClearHistory}
            disabled={clearing || runs.length === 0}
            title="Clear all finished agent runs from history"
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-xs font-medium rounded-md bg-white dark:bg-[#22252d] hover:bg-red-50 dark:hover:bg-red-500/15 hover:text-red-700 dark:hover:text-red-300 hover:border-red-200 dark:hover:border-red-500/40 border border-[#dcd8cd] dark:border-[#343844] text-[#3f3d38] dark:text-zinc-200 disabled:opacity-40"
          >
            <Trash2 className="w-3.5 h-3.5" />
            {clearing ? "Clearing..." : "Clear History"}
          </button>
          <button
            onClick={() => setModalOpen(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md bg-[#f4f2ec] dark:bg-[#262a34] hover:bg-[#eae7de] dark:hover:bg-[#303542] border border-[#dcd8cd] dark:border-[#3a3f4d] text-[#18181b] dark:text-zinc-100"
          >
            <Plus className="w-3.5 h-3.5" />
            New Task
          </button>
          <button
            onClick={handleLaunchDemoBatch}
            disabled={launchingBatch}
            className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold rounded-md bg-[#18181b] dark:bg-zinc-100 hover:bg-[#27272a] dark:hover:bg-white text-white dark:text-zinc-950 disabled:opacity-50"
          >
            <Rocket className="w-3.5 h-3.5" />
            {launchingBatch ? "Launching..." : `Launch ${maxAgents} Concurrent Agents`}
          </button>
        </div>
      </header>

      {errorBanner && (
        <div className="mx-5 mt-3 px-4 py-2 rounded-md bg-red-50 dark:bg-red-500/15 border border-red-200 dark:border-red-500/40 text-red-700 dark:text-red-300 text-xs font-mono">
          Backend connection error: {errorBanner}
        </div>
      )}

      {/* Main Workspace Directly Below Header: Slim 3-col Sidebar + Roomy 9-col Inspector */}
      <main className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-3.5 p-5 pb-3 min-h-0">
        <aside className="lg:col-span-3 bg-white dark:bg-[#181a20] border border-[#e4e1d8] dark:border-[#262a32] rounded-xl flex flex-col overflow-hidden min-h-[540px]">
          <div className="px-3.5 py-2.5 border-b border-[#ece9e0] dark:border-[#262a32] bg-[#faf9f6] dark:bg-[#1c1f26] flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[#64615a] dark:text-zinc-400">
              Agent Runs ({runs.length})
            </h2>
            <span className="inline-flex items-center gap-1 text-[11px] font-mono text-emerald-700 dark:text-emerald-400">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              Live
            </span>
          </div>
          <AgentList
            runs={runs}
            selectedId={selectedId}
            onSelect={setSelectedId}
            onCancel={handleCancelRun}
            maxAgents={maxAgents}
          />
        </aside>

        <section className="lg:col-span-9 bg-white dark:bg-[#181a20] border border-[#e4e1d8] dark:border-[#262a32] rounded-xl flex flex-col overflow-hidden min-h-[540px]">
          {selectedRun ? (
            <>
              {/* Run Header + Connected 4-Role Horizontal Stepper + 5-Tab Navigation */}
              <div className="px-5 py-3.5 border-b border-[#ece9e0] dark:border-[#262a32] space-y-3 bg-[#faf9f6]/60 dark:bg-[#1c1f26]">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-base font-bold text-[#18181b] dark:text-zinc-100 truncate">
                      {selectedRun.title}
                    </h2>
                    <p className="text-xs text-[#64615a] dark:text-zinc-400 truncate mt-0.5 font-mono">
                      {selectedRun.repo_url} · worker:{selectedRun.worker_id || "queued"} · sandbox:
                      {selectedRun.sandbox_id || "pending"} · iter {selectedRun.iteration}/
                      {selectedRun.max_iterations}
                    </p>
                  </div>

                  {/* Connected Horizontal 4-Role Stepper */}
                  <div className="flex items-center text-xs">
                    {ROLE_PIPELINE.map((role, idx) => {
                      const rawState = selectedRun.role_states?.[role.key] || "pending";
                      const st = rawState === "running" && runIsTerminal ? "failed" : rawState;
                      const dotClass =
                        st === "completed"
                          ? "bg-emerald-500 border-emerald-600 text-white"
                          : st === "running"
                          ? "bg-blue-600 border-blue-700 text-white"
                          : st === "failed"
                          ? "bg-red-600 border-red-700 text-white"
                          : "bg-white dark:bg-[#22252d] border-[#cfcabd] dark:border-[#3e4351] text-[#a39e93] dark:text-zinc-500";
                      const labelClass =
                        st === "completed"
                          ? "text-emerald-700 dark:text-emerald-400 font-semibold"
                          : st === "running"
                          ? "text-blue-700 dark:text-blue-400 font-semibold"
                          : st === "failed"
                          ? "text-red-700 dark:text-red-400 font-semibold"
                          : "text-[#7c7970] dark:text-zinc-500";
                      return (
                        <React.Fragment key={role.key}>
                          <div className="inline-flex items-center gap-1.5">
                            <span
                              className={`w-4 h-4 rounded-full border flex items-center justify-center shrink-0 ${dotClass}`}
                            >
                              {st === "completed" && <Check className="w-2.5 h-2.5 stroke-[3]" />}
                              {st === "running" && <Loader2 className="w-2.5 h-2.5 animate-spin" />}
                              {st === "failed" && <X className="w-2.5 h-2.5 stroke-[3]" />}
                            </span>
                            <span className={labelClass}>{role.label}</span>
                          </div>
                          {idx < ROLE_PIPELINE.length - 1 && (
                            <div
                              className={`w-5 h-px mx-2 ${
                                st === "completed"
                                  ? "bg-emerald-400 dark:bg-emerald-500/70"
                                  : "bg-[#dcd8cd] dark:bg-[#343844]"
                              }`}
                            />
                          )}
                        </React.Fragment>
                      );
                    })}
                  </div>
                </div>

                {/* Single-Row 5-Tab Navigation */}
                <div className="flex items-center gap-1 bg-[#f0eee8] dark:bg-[#121419] p-1 rounded-lg border border-[#e4e1d8] dark:border-[#262a32] overflow-x-auto">
                  {tabs.map((tab) => {
                    const Icon = tab.icon;
                    const active = activeTab === tab.key;
                    return (
                      <button
                        key={tab.key}
                        onClick={() => setActiveTab(tab.key)}
                        className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap transition-colors ${
                          active
                            ? "bg-white dark:bg-[#252932] text-[#18181b] dark:text-zinc-100 shadow-sm"
                            : "text-[#64615a] dark:text-zinc-400 hover:text-[#18181b] dark:hover:text-zinc-200"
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
                <div className="px-5 py-2.5 bg-amber-50 dark:bg-amber-500/12 border-b border-amber-200 dark:border-amber-500/30 flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-amber-900 dark:text-amber-200">
                    <span className="font-semibold">Awaiting Human Approval:</span> Tests passed and
                    Review Agent returned{" "}
                    <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                      {selectedRun.review_status || "ACCEPTED"}
                    </span>
                    .
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      disabled={approving}
                      onClick={() => handleReject(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium bg-white dark:bg-[#22252d] hover:bg-red-50 dark:hover:bg-red-500/20 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-500/40 disabled:opacity-50"
                    >
                      <X className="w-3.5 h-3.5" />
                      Reject
                    </button>
                    <button
                      disabled={approving}
                      onClick={() => handleApprove(selectedRun.id)}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-md text-xs font-semibold bg-emerald-600 hover:bg-emerald-700 text-white disabled:opacity-50"
                    >
                      <Check className="w-3.5 h-3.5" />
                      Approve &amp; Unlock Artifacts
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
            <div className="flex-1 flex flex-col items-center justify-center p-10 text-center text-[#706d65] dark:text-zinc-400">
              <Rocket className="w-8 h-8 text-[#a39e93] dark:text-zinc-500 mb-3" />
              <h3 className="text-base font-semibold text-[#18181b] dark:text-zinc-100">
                {maxAgents}-Agent Autonomous Coding Harness Ready
              </h3>
              <p className="text-sm text-[#7c7970] dark:text-zinc-400 max-w-md mt-1">
                Click{" "}
                <span className="font-semibold text-[#18181b] dark:text-zinc-100">
                  Launch {maxAgents} Concurrent Agents
                </span>{" "}
                or{" "}
                <span className="font-medium text-[#18181b] dark:text-zinc-100">New Task</span>{" "}
                (single task, ZIP upload, or Planner Fan-Out) to start.
              </p>
            </div>
          )}
        </section>
      </main>

      {/* Bottom Telemetry Strip */}
      <footer className="px-5 pb-4 pt-1">
        <MetricsBar metrics={metrics} />
      </footer>

      <LaunchModal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        onSubmit={handleCreateTask}
        onUploadZip={handleUploadZip}
      />
    </div>
  );
}
