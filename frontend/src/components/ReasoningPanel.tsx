import React from "react";
import { Brain } from "lucide-react";
import { StreamEvent } from "../types";

interface Props {
  events: StreamEvent[];
}

export const ReasoningPanel: React.FC<Props> = ({ events }) => {
  const thoughts = events.filter((e) => e.type === "reasoning");

  if (thoughts.length === 0) {
    return (
      <div className="p-8 text-center text-[#7c7970] dark:text-zinc-400 text-sm bg-white dark:bg-[#181a20] h-full">
        Agent reasoning steps will stream here in real time.
      </div>
    );
  }

  return (
    <div className="p-5 space-y-3.5 overflow-y-auto h-full bg-white dark:bg-[#181a20]">
      {thoughts.map((ev) => {
        const p = ev.payload as { title?: string; content?: string; plan?: string[] };
        return (
          <div
            key={ev.id}
            className="bg-[#faf9f6] dark:bg-[#1e2129] border border-[#e4e1d8] dark:border-[#2c303a] rounded-lg p-4 space-y-2.5"
          >
            <div className="flex items-center gap-2">
              <Brain className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0" />
              <span className="text-[11px] font-mono font-medium px-1.5 py-0.5 rounded bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-500/30">
                {ev.phase}
              </span>
              <h3 className="text-sm font-semibold text-[#18181b] dark:text-zinc-100">
                {p.title || "Reasoning"}
              </h3>
            </div>
            <p className="text-sm text-[#3f3d38] dark:text-zinc-200 leading-relaxed whitespace-pre-wrap">
              {p.content}
            </p>
            {Array.isArray(p.plan) && p.plan.length > 0 && (
              <div className="pt-2.5 border-t border-[#e6e3da] dark:border-[#2c303a]">
                <div className="text-xs font-semibold uppercase tracking-wider text-[#706d65] dark:text-zinc-400 mb-1.5">
                  Action Plan
                </div>
                <ol className="list-decimal list-inside space-y-1 text-xs text-[#3f3d38] dark:text-zinc-300">
                  {p.plan.map((step, idx) => (
                    <li key={idx}>{step}</li>
                  ))}
                </ol>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
};
