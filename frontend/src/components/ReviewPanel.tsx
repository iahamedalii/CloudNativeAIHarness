import React from "react";
import {
  ShieldCheck,
  ShieldAlert,
  Wrench,
  CheckCircle2,
  XCircle,
  Download,
  FileArchive,
  FileJson,
  Lock,
} from "lucide-react";
import { AgentRun, ReviewReport, ToolAuditRecord } from "../types";
import { api } from "../api";

interface Props {
  run: AgentRun;
  liveReview: ReviewReport | null;
  toolAudits: ToolAuditRecord[];
}

export const ReviewPanel: React.FC<Props> = ({ run, liveReview, toolAudits }) => {
  const review = liveReview || run.review_report;
  const downloadsUnlocked = run.status === "completed";

  return (
    <div className="p-5 space-y-4 overflow-y-auto h-full bg-white dark:bg-[#181a20]">
      {/* Deliverable Artifact Downloads — Strictly Gated on Approved/Completed Runs */}
      {downloadsUnlocked ? (
        <div className="bg-emerald-50/70 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/30 rounded-lg p-3.5 flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="text-xs font-semibold text-emerald-900 dark:text-emerald-300">
              Approved Artifacts Ready for Delivery
            </div>
            <div className="text-xs text-emerald-800/80 dark:text-emerald-200/80 mt-0.5">
              Verified patch, modified workspace archive, and full audit report
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={api.patchDownloadUrl(run.id)}
              download={`implementation-${run.id}.patch`}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md bg-[#18181b] dark:bg-zinc-100 hover:bg-[#27272a] dark:hover:bg-white text-white dark:text-zinc-950"
            >
              <Download className="w-3.5 h-3.5" />
              implementation.patch
            </a>
            <a
              href={api.zipDownloadUrl(run.id)}
              download={`modified-project-${run.id}.zip`}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md bg-white dark:bg-[#22252d] hover:bg-[#faf9f6] dark:hover:bg-[#2a2e38] text-[#18181b] dark:text-zinc-100 border border-[#d6d2c7] dark:border-[#343844]"
            >
              <FileArchive className="w-3.5 h-3.5 text-[#706d65] dark:text-zinc-400" />
              modified-project.zip
            </a>
            <a
              href={api.reportDownloadUrl(run.id)}
              download={`execution-report-${run.id}.json`}
              className="inline-flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-md bg-white dark:bg-[#22252d] hover:bg-[#faf9f6] dark:hover:bg-[#2a2e38] text-[#18181b] dark:text-zinc-100 border border-[#d6d2c7] dark:border-[#343844]"
            >
              <FileJson className="w-3.5 h-3.5 text-[#706d65] dark:text-zinc-400" />
              report.json
            </a>
          </div>
        </div>
      ) : run.status === "awaiting_approval" ? (
        <div className="bg-amber-50 dark:bg-amber-500/12 border border-amber-200 dark:border-amber-500/30 rounded-lg px-3.5 py-2.5 flex items-center gap-2 text-xs text-amber-900 dark:text-amber-200">
          <Lock className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400 shrink-0" />
          Artifact downloads (.patch, modified-project.zip, report.json) unlock once you approve this patch above.
        </div>
      ) : null}

      {/* Independent Review Agent Assessment */}
      <div className="bg-[#faf9f6] dark:bg-[#1e2129] border border-[#e4e1d8] dark:border-[#2c303a] rounded-lg p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {review?.status === "ACCEPTED" ? (
              <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            ) : (
              <ShieldAlert className="w-4 h-4 text-amber-600 dark:text-amber-400" />
            )}
            <h3 className="text-sm font-semibold text-[#18181b] dark:text-zinc-100">
              Review Agent — Independent Assessment
            </h3>
          </div>
          {review && (
            <span
              className={`text-xs font-mono font-medium px-2 py-0.5 rounded ${
                review.status === "ACCEPTED"
                  ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-500/30"
                  : "bg-amber-50 dark:bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30"
              }`}
            >
              {review.status}
            </span>
          )}
        </div>

        {review ? (
          <>
            <p className="text-sm text-[#3f3d38] dark:text-zinc-200 leading-relaxed">
              {review.summary}
            </p>

            {review.findings.length > 0 && (
              <div>
                <div className="text-xs font-semibold uppercase tracking-wider text-[#706d65] dark:text-zinc-400 mb-1.5">
                  Findings
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-[#3f3d38] dark:text-zinc-300">
                  {review.findings.map((f, i) => (
                    <li key={i}>{f}</li>
                  ))}
                </ul>
              </div>
            )}

            {review.security_notes.length > 0 && (
              <div className="pt-2.5 border-t border-[#e6e3da] dark:border-[#2c303a]">
                <div className="text-xs font-semibold uppercase tracking-wider text-[#706d65] dark:text-zinc-400 mb-1.5">
                  Security &amp; Safety Notes
                </div>
                <ul className="list-disc list-inside space-y-1 text-xs text-blue-900 dark:text-blue-300">
                  {review.security_notes.map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="pt-2.5 border-t border-[#e6e3da] dark:border-[#2c303a] text-xs text-[#57544d] dark:text-zinc-300">
              <span className="font-semibold text-[#18181b] dark:text-zinc-100">
                Recommendation:
              </span>{" "}
              {review.recommendation}
            </div>
          </>
        ) : (
          <p className="text-xs text-[#7c7970] dark:text-zinc-400">
            Waiting for Review Agent to inspect git diff and test evidence...
          </p>
        )}
      </div>

      {/* Permissioned Tool Registry Audit Log */}
      <div className="bg-white dark:bg-[#181a20] border border-[#e4e1d8] dark:border-[#2c303a] rounded-lg overflow-hidden">
        <div className="px-4 py-2.5 bg-[#faf9f6] dark:bg-[#1e2129] border-b border-[#e4e1d8] dark:border-[#2c303a] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Wrench className="w-3.5 h-3.5 text-[#706d65] dark:text-zinc-400" />
            <h3 className="text-xs font-semibold text-[#18181b] dark:text-zinc-100">
              Permissioned Tool Registry Audit ({toolAudits.length})
            </h3>
          </div>
          <span className="text-xs font-mono text-[#7c7970] dark:text-zinc-400">
            Least-Privilege RBAC
          </span>
        </div>

        {toolAudits.length === 0 ? (
          <div className="p-4 text-xs text-[#7c7970] dark:text-zinc-400">
            No tool invocations recorded yet.
          </div>
        ) : (
          <div className="divide-y divide-[#efece4] dark:divide-[#262a32]">
            {toolAudits.map((t) => (
              <div
                key={t.id}
                className="px-4 py-2.5 flex items-center justify-between gap-3 text-xs font-mono"
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  {t.allowed && t.ok ? (
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  ) : (
                    <XCircle className="w-3.5 h-3.5 text-red-600 dark:text-red-400 shrink-0" />
                  )}
                  <span className="px-1.5 py-0.5 rounded bg-stone-100 dark:bg-[#252932] text-stone-700 dark:text-zinc-300 border border-stone-200 dark:border-[#343844] text-[11px] shrink-0">
                    {t.role}
                  </span>
                  <span className="text-[#18181b] dark:text-zinc-100 font-semibold shrink-0">
                    {t.tool_name}
                  </span>
                  <span className="text-[#706d65] dark:text-zinc-400 truncate">{t.summary}</span>
                </div>
                <span className="text-[#7c7970] dark:text-zinc-400 shrink-0">
                  {t.duration_ms.toFixed(0)}ms
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
