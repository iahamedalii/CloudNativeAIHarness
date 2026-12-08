import React from "react";
import { Cpu, Zap, Database, CheckCircle2, Layers } from "lucide-react";
import { HarnessMetrics } from "../types";

interface Props {
  metrics: HarnessMetrics | null;
}

export const MetricsBar: React.FC<Props> = ({ metrics }) => {
  const cards = [
    {
      label: "Concurrent Agents",
      value: metrics ? `${metrics.active_agents} / ${metrics.max_concurrent_agents}` : "—",
      sub: metrics ? `${metrics.queued_tasks} queued` : "connecting...",
      icon: Cpu,
      accent: "text-cyan-400",
    },
    {
      label: "Avg Startup Time",
      value:
        metrics && metrics.avg_startup_ms > 0
          ? `${(metrics.avg_startup_ms / 1000).toFixed(2)}s`
          : "—",
      sub: metrics ? `${metrics.under_5s_rate}% under 5s SLA` : "target < 5.0s",
      icon: Zap,
      accent: "text-emerald-400",
    },
    {
      label: "Repo Cache Hit Rate",
      value: metrics ? `${metrics.cache_hit_rate}%` : "—",
      sub: "bare git mirror cache",
      icon: Database,
      accent: "text-violet-400",
    },
    {
      label: "Approved / Pending",
      value: metrics
        ? `${metrics.completed_runs} / ${metrics.awaiting_approval_runs}`
        : "—",
      sub: metrics ? `${metrics.failed_runs} failed • ${metrics.total_runs} total` : "",
      icon: CheckCircle2,
      accent: "text-amber-400",
    },
    {
      label: "Runtime Stack",
      value: metrics ? `${metrics.sandbox_driver.toUpperCase()}` : "—",
      sub: metrics ? `LLM: ${metrics.llm_provider}` : "",
      icon: Layers,
      accent: "text-sky-400",
    },
  ];

  return (
    <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
      {cards.map((c) => {
        const Icon = c.icon;
        return (
          <div
            key={c.label}
            className="bg-slate-900/90 border border-slate-800 rounded-xl px-4 py-3 flex items-start justify-between"
          >
            <div>
              <div className="text-xs uppercase tracking-wider text-slate-400">{c.label}</div>
              <div className="text-xl font-semibold text-slate-100 mt-1">{c.value}</div>
              <div className="text-xs text-slate-500 mt-0.5">{c.sub}</div>
            </div>
            <Icon className={`w-5 h-5 ${c.accent} opacity-80`} />
          </div>
        );
      })}
    </div>
  );
};
