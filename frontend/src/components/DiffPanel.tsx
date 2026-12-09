import React from "react";
import { FileCode2 } from "lucide-react";
import { AgentRun } from "../types";

interface Props {
  run: AgentRun;
  liveDiff: string;
}

export const DiffPanel: React.FC<Props> = ({ run, liveDiff }) => {
  const diff = liveDiff || run.patch_diff;

  if (!diff) {
    return (
      <div className="p-8 text-center text-[#7c7970] dark:text-zinc-400 text-sm bg-white dark:bg-[#181a20] h-full">
        Unified git diff will appear here once the agent reaches Review.
      </div>
    );
  }

  const lines = diff.split("\n");

  return (
    <div className="flex flex-col h-full bg-white dark:bg-[#181a20]">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-[#faf9f6] dark:bg-[#1c1f26] border-b border-[#e4e1d8] dark:border-[#262a32]">
        <div className="flex items-center gap-3 text-xs font-mono">
          <span className="inline-flex items-center gap-1.5 text-[#18181b] dark:text-zinc-100 font-medium">
            <FileCode2 className="w-4 h-4 text-[#706d65] dark:text-zinc-400" />
            {run.files_changed} file(s) changed
          </span>
          <span className="text-emerald-700 dark:text-emerald-400 font-semibold">
            +{run.lines_added}
          </span>
          <span className="text-red-600 dark:text-red-400 font-semibold">
            -{run.lines_removed}
          </span>
        </div>
        <span className="text-xs text-[#7c7970] dark:text-zinc-400">
          Downloads unlock in{" "}
          <span className="font-medium text-[#18181b] dark:text-zinc-100">Review &amp; Audit</span>{" "}
          after approval
        </span>
      </div>

      <div className="flex-1 overflow-auto bg-white dark:bg-[#14161a] p-3 font-mono text-xs leading-5">
        {lines.map((line, idx) => {
          let cls = "text-[#27272a] dark:text-zinc-300";
          if (line.startsWith("+++") || line.startsWith("---")) {
            cls = "text-[#706d65] dark:text-zinc-400 font-semibold";
          } else if (line.startsWith("+")) {
            cls = "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-900 dark:text-emerald-300";
          } else if (line.startsWith("-")) {
            cls = "bg-red-50 dark:bg-red-500/15 text-red-900 dark:text-red-300";
          } else if (line.startsWith("@@")) {
            cls = "bg-blue-50 dark:bg-blue-500/15 text-blue-800 dark:text-blue-300";
          } else if (line.startsWith("diff --git")) {
            cls = "text-[#18181b] dark:text-zinc-100 font-semibold pt-2";
          }
          return (
            <div key={idx} className={`px-2 whitespace-pre ${cls}`}>
              {line || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
};
