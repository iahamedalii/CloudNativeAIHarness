import React from "react";
import { Cpu, Zap, Database, CheckCircle2, Layers } from "lucide-react";
import { HarnessMetrics } from "../types";

interface Props {
  metrics: HarnessMetrics | null;
}

export const MetricsBar: React.FC<Props> = ({ metrics }) => {
  const dbLabel = metrics?.database_backend === "postgresql" ? "PG" : "SQLite";
  const qLabel = metrics?.queue_backend === "redis" ? "Redis" : "Mem";
  const workerLabel =
    metrics && metrics.active_workers > 0
      ? `${metrics.active_workers}W`
      : metrics?.execution_mode === "worker"
      ? "0W"
      : "inline";

  const items = [
    {
      label: "Agents",
      value: metrics ? `${metrics.active_agents}/${metrics.max_concurrent_agents}` : "—",
      sub: metrics ? `${metrics.queued_tasks} queued` : "",
      icon: Cpu,
      accent: "text-cyan-400",
    },
    {
      label: "Avg Startup",
      value:
        metrics && metrics.avg_startup_ms > 0
          ? `${(metrics.avg_startup_ms / 1000).toFixed(2)}s`
          : "—",
      sub: metrics ? `${metrics.under_5s_rate}% <5s` : "",
      icon: Zap,
      accent: "text-emerald-400",
    },
    {
      label: "Repo Cache",
      value: metrics ? `${metrics.cache_hit_rate}%` : "—",
      sub: "bare mirror",
      icon: Database,
      accent: "text-violet-400",
    },
    {
      label: "Approved / Pending",
      value: metrics
        ? `${metrics.completed_runs} / ${metrics.awaiting_approval_runs}`
        : "—",
      sub: metrics ? `${metrics.failed_runs} failed` : "",
      icon: CheckCircle2,
      accent: "text-amber-400",
    },
    {
      label: "Cluster Stack",
      value: metrics ? `${dbLabel} + ${qLabel} · ${workerLabel}` : "—",
      sub: metrics ? `${metrics.sandbox_driver} · ${metrics.llm_provider}` : "",
      icon: Layers,
      accent: "text-sky-400",
    },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
      {items.map((c) => {
        const Icon = c.icon;
        return (
          <div
            key={c.label}
            className="bg-slate-900/80 border border-slate-800/90 rounded-lg px-3 py-2 flex items-center justify-between gap-2"
          >
            <div className="min-w-0">
              <div className="text-[10px] uppercase tracking-wider text-slate-400 truncate">
                {c.label}
              </div>
              <div className="flex items-baseline gap-1.5 mt-0.5">
                <span className="text-sm font-semibold text-slate-100 truncate">{c.value}</span>
                {c.sub && <span className="text-[11px] text-slate-500 truncate">{c.sub}</span>}
              </div>
            </div>
            <Icon className={`w-4 h-4 ${c.accent} opacity-80 shrink-0`} />
          </div>
        );
      })}
    </div>
  );
};
