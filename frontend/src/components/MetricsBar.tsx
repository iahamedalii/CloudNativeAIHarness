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
      label: "Concurrent Agents",
      value: metrics ? `${metrics.active_agents} / ${metrics.max_concurrent_agents}` : "—",
      sub: metrics ? `${metrics.queued_tasks} queued` : "",
      icon: Cpu,
      accent: "text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-500/15",
    },
    {
      label: "Avg Startup",
      value:
        metrics && metrics.avg_startup_ms > 0
          ? `${(metrics.avg_startup_ms / 1000).toFixed(2)}s`
          : "—",
      sub: metrics ? `${metrics.under_5s_rate}% <5s SLA` : "",
      icon: Zap,
      accent: "text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-500/15",
    },
    {
      label: "Repo Cache",
      value: metrics ? `${metrics.cache_hit_rate}%` : "—",
      sub: "bare mirror",
      icon: Database,
      accent: "text-stone-700 dark:text-zinc-300 bg-stone-100 dark:bg-[#252932]",
    },
    {
      label: "Approved / Pending",
      value: metrics
        ? `${metrics.completed_runs} / ${metrics.awaiting_approval_runs}`
        : "—",
      sub: metrics ? `${metrics.failed_runs} failed` : "",
      icon: CheckCircle2,
      accent: "text-amber-700 dark:text-amber-400 bg-amber-50 dark:bg-amber-500/15",
    },
    {
      label: "Cluster Stack",
      value: metrics ? `${dbLabel} + ${qLabel} · ${workerLabel}` : "—",
      sub: metrics ? `${metrics.sandbox_driver} · ${metrics.llm_provider}` : "",
      icon: Layers,
      accent: "text-stone-700 dark:text-zinc-300 bg-stone-100 dark:bg-[#252932]",
    },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
      {items.map((c) => {
        const Icon = c.icon;
        return (
          <div
            key={c.label}
            className="bg-white dark:bg-[#181a20] border border-[#e4e1d8] dark:border-[#262a32] rounded-lg px-3.5 py-2.5 flex items-center justify-between gap-2"
          >
            <div className="min-w-0">
              <div className="text-xs font-medium text-[#64615a] dark:text-zinc-400 truncate">
                {c.label}
              </div>
              <div className="flex items-baseline gap-1.5 mt-0.5">
                <span className="text-sm font-semibold text-[#18181b] dark:text-zinc-100 truncate">
                  {c.value}
                </span>
                {c.sub && (
                  <span className="text-xs font-mono text-[#7c7970] dark:text-zinc-400 truncate">
                    {c.sub}
                  </span>
                )}
              </div>
            </div>
            <div className={`p-1.5 rounded-md shrink-0 ${c.accent}`}>
              <Icon className="w-4 h-4" />
            </div>
          </div>
        );
      })}
    </div>
  );
};
