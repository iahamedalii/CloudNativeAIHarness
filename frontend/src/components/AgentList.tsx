import React from "react";
import { CheckCircle2, XCircle, Loader2, Clock, StopCircle, Zap, ShieldAlert } from "lucide-react";
import { AgentRun } from "../types";

interface Props {
  runs: AgentRun[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCancel: (id: string) => void;
}

const phaseColors: Record<string, string> = {
  QUEUED: "bg-slate-800 text-slate-300",
  PROVISIONING: "bg-indigo-950 text-indigo-300 border border-indigo-800/60",
  ANALYZING: "bg-sky-950 text-sky-300 border border-sky-800/60",
  PLANNING: "bg-violet-950 text-violet-300 border border-violet-800/60",
  CODING: "bg-amber-950 text-amber-300 border border-amber-800/60",
  TESTING: "bg-cyan-950 text-cyan-300 border border-cyan-800/60",
  SELF_HEALING: "bg-orange-950 text-orange-300 border border-orange-800/60",
  REVIEWING: "bg-fuchsia-950 text-fuchsia-300 border border-fuchsia-800/60",
  AWAITING_APPROVAL: "bg-amber-950 text-amber-300 border border-amber-700/80",
  PATCH_DELIVERY: "bg-teal-950 text-teal-300 border border-teal-800/60",
  DONE: "bg-emerald-950 text-emerald-300 border border-emerald-800/60",
  REJECTED: "bg-rose-950 text-rose-300 border border-rose-800/60",
  FAILED: "bg-rose-950 text-rose-300 border border-rose-800/60",
};

export const AgentList: React.FC<Props> = ({ runs, selectedId, onSelect, onCancel }) => {
  if (runs.length === 0) {
    return (
      <div className="p-5 text-center text-slate-500 text-xs">
        No agent runs yet. Click <span className="text-cyan-400 font-medium">Launch 5 Concurrent Agents</span> or{" "}
        <span className="text-slate-300 font-medium">New Task</span>.
      </div>
    );
  }

  return (
    <div className="divide-y divide-slate-800/70 overflow-y-auto">
      {runs.map((run) => {
        const isSelected = run.id === selectedId;
        const isActive = run.status === "running" || run.status === "queued";
        return (
          <div
            key={run.id}
            onClick={() => onSelect(run.id)}
            className={`px-3 py-2.5 cursor-pointer transition-colors ${
              isSelected
                ? "bg-slate-800/90 border-l-2 border-l-cyan-400"
                : "hover:bg-slate-900/80 border-l-2 border-l-transparent"
            }`}
          >
            <div className="flex items-center justify-between gap-1.5">
              <div className="flex items-center gap-1.5 min-w-0">
                {run.status === "completed" && (
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                )}
                {run.status === "awaiting_approval" && (
                  <ShieldAlert className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                )}
                {(run.status === "failed" ||
                  run.status === "cancelled" ||
                  run.status === "rejected") && (
                  <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                )}
                {run.status === "running" && (
                  <Loader2 className="w-3.5 h-3.5 text-cyan-400 animate-spin shrink-0" />
                )}
                {run.status === "queued" && (
                  <Clock className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                )}
                <span className="text-xs font-medium text-slate-100 truncate">
                  {run.title}
                </span>
              </div>

              {isActive && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onCancel(run.id);
                  }}
                  title="Cancel agent"
                  className="text-slate-400 hover:text-rose-400 transition-colors"
                >
                  <StopCircle className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="flex items-center justify-between mt-1.5 gap-1.5">
              <span
                className={`text-[9px] font-mono px-1.5 py-0.5 rounded-full ${
                  phaseColors[run.phase] || "bg-slate-800 text-slate-300"
                }`}
              >
                {run.phase}
              </span>

              <div className="flex items-center gap-1.5 text-[10px] font-mono text-slate-400">
                {run.startup_ms !== null && (
                  <span className="inline-flex items-center gap-0.5 text-emerald-400">
                    <Zap className="w-2.5 h-2.5" />
                    {(run.startup_ms / 1000).toFixed(2)}s
                  </span>
                )}
                {run.files_changed > 0 && (
                  <span>
                    <span className="text-emerald-400">+{run.lines_added}</span>{" "}
                    <span className="text-rose-400">-{run.lines_removed}</span>
                  </span>
                )}
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
