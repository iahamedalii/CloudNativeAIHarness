import React, { useEffect, useRef } from "react";
import { StreamEvent } from "../types";

interface Props {
  events: StreamEvent[];
}

export const TerminalPanel: React.FC<Props> = ({ events }) => {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const chunks = events.filter((e) => e.type === "terminal");

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chunks.length]);

  if (chunks.length === 0) {
    return (
      <div className="p-8 text-center text-slate-500 text-sm font-mono">
        No sandbox terminal output yet...
      </div>
    );
  }

  return (
    <div className="bg-black/80 h-full overflow-y-auto p-4 font-mono text-xs leading-relaxed">
      {chunks.map((ev) => {
        const p = ev.payload as { stream?: string; chunk?: string };
        const color =
          p.stream === "cmd"
            ? "text-cyan-400 font-semibold"
            : p.stream === "stderr"
            ? "text-amber-300"
            : "text-slate-200";
        return (
          <span key={ev.id} className={`${color} whitespace-pre-wrap break-all`}>
            {p.chunk}
          </span>
        );
      })}
      <div ref={bottomRef} />
    </div>
  );
};
