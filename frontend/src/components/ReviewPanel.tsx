import React from "react";
import { ShieldCheck, ShieldAlert, Wrench, CheckCircle2, XCircle } from "lucide-react";
import { AgentRun, ReviewReport, ToolAuditRecord } from "../types";

interface Props {
  run: AgentRun;
  liveReview: ReviewReport | null;
  toolAudits: ToolAuditRecord[];
}

export const ReviewPanel: React.FC<Props> = ({ run, liveReview, toolAudits }) => {
  const review = liveReview || run.review_report;

  return (
    <div className="p-4 space-y-5 overflow-y-auto h-full">
      {/* Independent Review Agent Assessment */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-xl p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {review?.status === "ACCEPTED" ? (
              <ShieldCheck className="w-5 h-5 text-emerald-400" />
            ) : (
              <ShieldAlert className="w-5 h-5 text-amber-400" />
            )}
            <h3 className="text-sm font-semibold text-slate-100">
              Review Agent — Independent Assessment
            </h3>
          </div>
          {review && (
            <span
              className={`text-xs font-mono px-2.5 py-0.5 rounded-full ${
                review.status === "ACCEPTED"
                  ? "bg-emerald-950 text-emerald-300 border border-emerald-800"
                  : "bg-amber-950 text-amber-300 border border-amber-800"
              }`}
            >
              {review.status}
            </span>
          )}
        </div>

        {review ? (
          <>
            <p className="text-sm text-slate-300">{review.summary}</p>

            {review.findings.length > 0 && (
              <div>
                <div className="text-xs uppercase tracking-wider text-slate-400 mb-1.5">
                  Findings
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-slate-300">
                  {review.findings.map((f, i) => (
                    <li key={i}>{f}</li>
                  ))}
                </ul>
              </div>
            )}

            {review.security_notes.length > 0 && (
              <div className="pt-2 border-t border-slate-800">
                <div className="text-xs uppercase tracking-wider text-slate-400 mb-1.5">
                  Security & Safety Notes
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-cyan-300/90">
                  {review.security_notes.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="pt-2 border-t border-slate-800 text-xs text-slate-400">
              <span className="font-semibold text-slate-200">Recommendation:</span>{" "}
              {review.recommendation}
            </div>
          </>
        ) : (
          <p className="text-xs text-slate-500">
            Waiting for Review Agent to inspect git diff and test evidence...
          </p>
        )}
      </div>

      {/* Permissioned Tool Registry Audit Log */}
      <div className="bg-slate-900/80 border border-slate-800 rounded-xl overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Wrench className="w-4 h-4 text-cyan-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Permissioned Tool Registry Audit ({toolAudits.length})
            </h3>
          </div>
          <span className="text-[11px] font-mono text-slate-500">Least-Privilege RBAC</span>
        </div>

        {toolAudits.length === 0 ? (
          <div className="p-4 text-xs text-slate-500">No tool invocations recorded yet.</div>
        ) : (
          <div className="divide-y divide-slate-800/70">
            {toolAudits.map((t) => (
              <div
                key={t.id}
                className="px-4 py-2.5 flex items-center justify-between gap-3 text-xs font-mono"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  {t.allowed && t.ok ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  )}
                  <span className="px-1.5 py-0.5 rounded bg-slate-800 text-violet-300 text-[10px] shrink-0">
                    {t.role}
                  </span>
                  <span className="text-cyan-300 font-semibold shrink-0">{t.tool_name}</span>
                  <span className="text-slate-400 truncate">{t.summary}</span>
                </div>
                <span className="text-slate-500 shrink-0">{t.duration_ms.toFixed(0)}ms</span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
