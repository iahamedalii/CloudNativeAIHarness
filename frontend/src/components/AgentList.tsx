import React from "react";
import { CheckCircle2, XCircle, Loader2, Clock, StopCircle, Zap, ShieldAlert, GitFork } from "lucide-react";
import { AgentRun } from "../types";

interface Props {
  runs: AgentRun[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCancel: (id: string) => void;
  maxAgents: number;
}

const phaseStyle = (phase: string): string => {
  if (phase === "DONE")
    return "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/30";
  if (phase === "AWAITING_APPROVAL")
    return "bg-amber-50 dark:bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30";
  if (phase === "FAILED" || phase === "REJECTED")
    return "bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border border-red-200 dark:border-red-500/30";
  if (phase === "QUEUED")
    return "bg-stone-100 dark:bg-[#252932] text-stone-600 dark:text-zinc-300 border border-stone-200 dark:border-[#343844]";
  return "bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30";
};

function orderRunsHierarchically(runs: AgentRun[]): AgentRun[] {
  const childrenByParent = new Map<string, AgentRun[]>();
  const runIds = new Set(runs.map((r) => r.id));

  for (const r of runs) {
    if (r.parent_run_id && runIds.has(r.parent_run_id)) {
      const list = childrenByParent.get(r.parent_run_id) || [];
      list.push(r);
      childrenByParent.set(r.parent_run_id, list);
    }
  }

  for (const [pid, list] of childrenByParent.entries()) {
    list.sort((a, b) => a.title.localeCompare(b.title));
    childrenByParent.set(pid, list);
  }

  const ordered: AgentRun[] = [];
  for (const r of runs) {
    if (r.parent_run_id && runIds.has(r.parent_run_id)) {
      continue;
    }
    ordered.push(r);
    const kids = childrenByParent.get(r.id);
    if (kids && kids.length > 0) {
      ordered.push(...kids);
    }
  }
  return ordered;
}

export const AgentList: React.FC<Props> = ({ runs, selectedId, onSelect, onCancel, maxAgents }) => {
  if (runs.length === 0) {
    return (
      <div className="p-5 text-center text-[#7c7970] dark:text-zinc-400 text-xs leading-relaxed">
        No agent runs yet. Click{" "}
        <span className="text-[#18181b] dark:text-zinc-100 font-semibold">
          Launch {maxAgents} Concurrent Agents
        </span>{" "}
        or{" "}
        <span className="text-[#18181b] dark:text-zinc-100 font-medium">New Task</span>.
      </div>
    );
  }

  const orderedRuns = orderRunsHierarchically(runs);

  return (
    <div className="divide-y divide-[#ece9e0] dark:divide-[#262a32] overflow-y-auto">
      {orderedRuns.map((run) => {
        const isSelected = run.id === selectedId;
        const isActive = run.status === "running" || run.status === "queued";
        const isChild = Boolean(run.parent_run_id);
        return (
          <div
            key={run.id}
            onClick={() => onSelect(run.id)}
            className={`px-3.5 py-2.5 cursor-pointer transition-colors ${
              isChild ? "pl-6 bg-[#faf9f6] dark:bg-[#15171c]" : ""
            } ${
              isSelected
                ? "bg-[#f1efe8] dark:bg-[#232731] border-l-[3px] border-l-[#18181b] dark:border-l-zinc-100"
                : "hover:bg-[#f8f7f3] dark:hover:bg-[#1e2129] border-l-[3px] border-l-transparent"
            }`}
          >
            <div className="flex items-center justify-between gap-1.5">
              <div className="flex items-center gap-1.5 min-w-0">
                {run.status === "completed" && (
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                )}
                {run.status === "awaiting_approval" && (
                  <ShieldAlert className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
                )}
                {(run.status === "failed" ||
                  run.status === "cancelled" ||
                  run.status === "rejected") && (
                  <XCircle className="w-4 h-4 text-red-600 dark:text-red-400 shrink-0" />
                )}
                {run.status === "running" && (
                  <Loader2 className="w-4 h-4 text-blue-600 dark:text-blue-400 animate-spin shrink-0" />
                )}
                {run.status === "queued" && (
                  <Clock className="w-4 h-4 text-stone-400 dark:text-zinc-500 shrink-0" />
                )}
                {run.is_fanout_parent && (
                  <GitFork className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400 shrink-0" />
                )}
                <span className="text-xs font-semibold text-[#18181b] dark:text-zinc-100 truncate">
                  {isChild ? `↳ ${run.title}` : run.title}
                </span>
              </div>

              {isActive && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    onCancel(run.id);
                  }}
                  title="Cancel agent"
                  className="text-stone-400 dark:text-zinc-500 hover:text-red-600 dark:hover:text-red-400 transition-colors"
                >
                  <StopCircle className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="flex items-center justify-between mt-1.5 gap-1.5">
              <div className="flex items-center gap-1">
                <span className={`text-[11px] font-medium px-1.5 py-0.5 rounded ${phaseStyle(run.phase)}`}>
                  {run.phase}
                </span>
                {run.is_fanout_parent && (
                  <span className="text-[11px] font-mono px-1.5 py-0.5 rounded bg-stone-100 dark:bg-[#252932] text-stone-700 dark:text-zinc-300 border border-stone-200 dark:border-[#343844]">
                    FAN-OUT {run.subtask_ids?.length || run.max_subtasks}x
                  </span>
                )}
              </div>

              <div className="flex items-center gap-1.5 text-[11px] font-mono text-[#7c7970] dark:text-zinc-400">
                {run.startup_ms !== null && (
                  <span className="inline-flex items-center gap-0.5 text-emerald-700 dark:text-emerald-400">
                    <Zap className="w-3 h-3" />
                    {(run.startup_ms / 1000).toFixed(2)}s
                  </span>
                )}
                {run.files_changed > 0 && (
                  <span>
                    <span className="text-emerald-700 dark:text-emerald-400 font-medium">
                      +{run.lines_added}
                    </span>{" "}
                    <span className="text-red-600 dark:text-red-400 font-medium">
                      -{run.lines_removed}
                    </span>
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
