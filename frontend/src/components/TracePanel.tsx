import React from "react";
import { CheckCircle2, XCircle, Clock } from "lucide-react";
import { StreamEvent } from "../types";

interface Props {
  events: StreamEvent[];
}

export const TracePanel: React.FC<Props> = ({ events }) => {
  const traces = events.filter((e) => e.type === "trace" || e.type === "startup_metrics");

  if (traces.length === 0) {
    return (
      <div className="p-8 text-center text-slate-500 text-sm">
        Waiting for live execution trace events...
      </div>
    );
  }

  return (
    <div className="p-4 space-y-2.5 overflow-y-auto h-full">
      {traces.map((ev) => {
        if (ev.type === "startup_metrics") {
          const p = ev.payload as {
            driver?: string;
            cache_hit?: boolean;
            repo_prepare_ms?: number;
            sandbox_boot_ms?: number;
            total_startup_ms?: number;
            base_commit?: string;
          };
          return (
            <div
              key={ev.id}
              className="bg-emerald-950/30 border border-emerald-800/50 rounded-xl p-3.5 text-xs font-mono"
            >
              <div className="flex items-center justify-between text-emerald-300 font-semibold">
                <span>SANDBOX STARTUP TELEMETRY</span>
                <span>{((p.total_startup_ms || 0) / 1000).toFixed(2)}s TOTAL</span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-2 text-slate-300">
                <div>Driver: {p.driver}</div>
                <div>Cache: {p.cache_hit ? "WARM HIT" : "COLD MISS"}</div>
                <div>Repo Prep: {p.repo_prepare_ms}ms</div>
                <div>Container Boot: {p.sandbox_boot_ms}ms</div>
              </div>
            </div>
          );
        }

        const p = ev.payload as {
          step?: string;
          detail?: string;
          duration_ms?: number;
          ok?: boolean;
        };
        const ok = p.ok !== false;
        return (
          <div
            key={ev.id}
            className="flex items-start gap-3 bg-slate-900/70 border border-slate-800 rounded-xl p-3.5"
          >
            {ok ? (
              <CheckCircle2 className="w-4 h-4 text-emerald-400 mt-0.5 shrink-0" />
            ) : (
              <XCircle className="w-4 h-4 text-rose-400 mt-0.5 shrink-0" />
            )}
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-slate-800 text-cyan-300">
                    {ev.phase}
                  </span>
                  <span className="text-sm font-medium text-slate-100">{p.step}</span>
                </div>
                {typeof p.duration_ms === "number" && (
                  <span className="inline-flex items-center gap-1 text-xs font-mono text-slate-400">
                    <Clock className="w-3 h-3" />
                    {p.duration_ms.toFixed(0)}ms
                  </span>
                )}
              </div>
              {p.detail && <p className="text-xs text-slate-400 mt-1 break-words">{p.detail}</p>}
            </div>
          </div>
        );
      })}
    </div>
  );
};
