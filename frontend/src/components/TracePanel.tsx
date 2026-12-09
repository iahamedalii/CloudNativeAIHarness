import React from "react";
import { CheckCircle2, XCircle, Clock, Zap } from "lucide-react";
import { StreamEvent } from "../types";

interface Props {
  events: StreamEvent[];
}

export const TracePanel: React.FC<Props> = ({ events }) => {
  const startupEvent = events.find((e) => e.type === "startup_metrics");
  const traces = events.filter((e) => e.type === "trace");

  if (!startupEvent && traces.length === 0) {
    return (
      <div className="p-8 text-center text-[#7c7970] dark:text-zinc-400 text-sm bg-white dark:bg-[#181a20] h-full">
        Waiting for live execution trace events...
      </div>
    );
  }

  const startupPayload = startupEvent?.payload as
    | {
        driver?: string;
        cache_hit?: boolean;
        repo_prepare_ms?: number;
        sandbox_boot_ms?: number;
        total_startup_ms?: number;
      }
    | undefined;

  return (
    <div className="p-5 space-y-5 overflow-y-auto h-full bg-white dark:bg-[#181a20]">
      {startupPayload && (
        <div className="bg-emerald-50/70 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/30 rounded-lg px-4 py-3 text-xs">
          <div className="flex items-center justify-between text-emerald-800 dark:text-emerald-300 font-semibold">
            <span className="inline-flex items-center gap-1.5">
              <Zap className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
              Sandbox Startup Telemetry
            </span>
            <span className="font-mono">
              {((startupPayload.total_startup_ms || 0) / 1000).toFixed(2)}s total
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-2 text-emerald-900/80 dark:text-emerald-200/85 font-mono text-xs">
            <div>Driver: {startupPayload.driver}</div>
            <div>Cache: {startupPayload.cache_hit ? "WARM HIT" : "COLD MISS"}</div>
            <div>Repo Prep: {startupPayload.repo_prepare_ms}ms</div>
            <div>Container Boot: {startupPayload.sandbox_boot_ms}ms</div>
          </div>
        </div>
      )}

      {/* Vertical Connected Execution Timeline */}
      <div className="relative pl-6 space-y-4">
        <div className="absolute left-[11px] top-2 bottom-2 w-px bg-[#e4e1d8] dark:bg-[#2c303a]" />

        {traces.map((ev) => {
          const p = ev.payload as {
            step?: string;
            detail?: string;
            duration_ms?: number;
            ok?: boolean;
          };
          const ok = p.ok !== false;
          return (
            <div key={ev.id} className="relative">
              <div className="absolute -left-6 top-0.5 bg-white dark:bg-[#181a20] p-0.5 rounded-full">
                {ok ? (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                ) : (
                  <XCircle className="w-4 h-4 text-red-600 dark:text-red-400" />
                )}
              </div>

              <div
                className={`rounded-lg border px-4 py-3 ${
                  ok
                    ? "bg-[#faf9f6] dark:bg-[#1e2129] border-[#e6e3da] dark:border-[#2c303a]"
                    : "bg-red-50/60 dark:bg-red-500/10 border-red-200 dark:border-red-500/35"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <span
                      className={`text-[11px] font-mono font-medium px-1.5 py-0.5 rounded ${
                        ok
                          ? "bg-white dark:bg-[#262a34] text-[#57544d] dark:text-zinc-300 border border-[#e0ddd3] dark:border-[#363b47]"
                          : "bg-red-100 dark:bg-red-500/20 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-500/40"
                      }`}
                    >
                      {ev.phase}
                    </span>
                    <span className="text-sm font-semibold text-[#18181b] dark:text-zinc-100">
                      {p.step}
                    </span>
                  </div>
                  {typeof p.duration_ms === "number" && (
                    <span className="inline-flex items-center gap-1 text-xs font-mono text-[#7c7970] dark:text-zinc-400">
                      <Clock className="w-3.5 h-3.5" />
                      {p.duration_ms.toFixed(0)}ms
                    </span>
                  )}
                </div>
                {p.detail && (
                  <p
                    className={`text-xs mt-1.5 leading-relaxed break-words ${
                      ok ? "text-[#57544d] dark:text-zinc-300" : "text-red-800 dark:text-red-300"
                    }`}
                  >
                    {p.detail}
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};
