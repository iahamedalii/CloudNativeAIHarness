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
      <div className="p-8 text-center text-slate-500 text-sm">
        Agent reasoning steps will stream here in real time.
      </div>
    );
  }

  return (
    <div className="p-4 space-y-3 overflow-y-auto h-full">
      {thoughts.map((ev) => {
        const p = ev.payload as { title?: string; content?: string; plan?: string[] };
        return (
          <div
            key={ev.id}
            className="bg-slate-900/80 border border-slate-800 rounded-xl p-4 space-y-2.5"
          >
            <div className="flex items-center gap-2">
              <Brain className="w-4 h-4 text-violet-400 shrink-0" />
              <span className="text-xs font-mono px-1.5 py-0.5 rounded bg-violet-950 text-violet-300 border border-violet-800/60">
                {ev.phase}
              </span>
              <h3 className="text-sm font-semibold text-slate-100">{p.title || "Reasoning"}</h3>
            </div>
            <p className="text-sm text-slate-300 leading-relaxed whitespace-pre-wrap">
              {p.content}
            </p>
            {Array.isArray(p.plan) && p.plan.length > 0 && (
              <div className="pt-2 border-t border-slate-800">
                <div className="text-xs uppercase tracking-wider text-slate-400 mb-1.5">
                  Action Plan
                </div>
                <ol className="list-decimal list-inside space-y-1 text-xs text-slate-300">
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
