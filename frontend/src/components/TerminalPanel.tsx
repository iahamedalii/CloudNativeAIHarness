import React, { useEffect, useRef } from "react";
import { Server, Box } from "lucide-react";
import { AgentRun, StreamEvent } from "../types";

interface Props {
  run: AgentRun;
  events: StreamEvent[];
}

export const TerminalPanel: React.FC<Props> = ({ run, events }) => {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const chunks = events.filter((e) => e.type === "terminal");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chunks.length]);

  return (
    <div className="bg-[#14161a] h-full flex flex-col">
      <div className="px-4 py-2 bg-[#1c1f26] border-b border-[#2b2f3a] flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-zinc-400">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5 text-emerald-400">
            <Server className="w-3.5 h-3.5" />
            executor: {run.worker_id || "pending-worker"}
          </span>
          <span className="inline-flex items-center gap-1.5 text-sky-400">
            <Box className="w-3.5 h-3.5" />
            sandbox: {run.sandbox_driver || "docker"}:{run.sandbox_id || "pending"}
          </span>
        </div>
        <span className="text-zinc-400">
          attempt #{Math.max(1, run.attempt_count || 1)} · {run.phase}
        </span>
      </div>

      {chunks.length === 0 ? (
        <div className="p-8 text-center text-zinc-400 text-sm font-mono">
          Waiting for worker executor &amp; sandbox terminal output...
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-4 font-mono text-xs leading-relaxed">
          {chunks.map((ev) => {
            const p = ev.payload as { stream?: string; chunk?: string };
            const color =
              p.stream === "meta"
                ? "text-emerald-400"
                : p.stream === "cmd"
                ? "text-sky-300 font-semibold"
                : p.stream === "stderr"
                ? "text-amber-300"
                : "text-zinc-200";
            return (
              <span key={ev.id} className={`${color} whitespace-pre-wrap break-all`}>
                {p.chunk}
              </span>
            );
          })}
          <div ref={bottomRef} />
        </div>
      )}
    </div>
  );
};
