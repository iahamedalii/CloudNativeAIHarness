import React from "react";
import { Download, FileCode2, FileArchive, FileJson } from "lucide-react";
import { AgentRun } from "../types";
import { api } from "../api";

interface Props {
  run: AgentRun;
  liveDiff: string;
}

export const DiffPanel: React.FC<Props> = ({ run, liveDiff }) => {
  const diff = liveDiff || run.patch_diff;

  if (!diff) {
    return (
      <div className="p-8 text-center text-slate-500 text-sm">
        Unified git diff and downloadable artifacts will appear here once the agent reaches Review.
      </div>
    );
  }

  const lines = diff.split("\n");

  return (
    <div className="flex flex-col h-full">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-slate-900 border-b border-slate-800">
        <div className="flex items-center gap-3 text-xs font-mono">
          <span className="inline-flex items-center gap-1.5 text-slate-300">
            <FileCode2 className="w-4 h-4 text-cyan-400" />
            {run.files_changed} file(s) changed
          </span>
          <span className="text-emerald-400">+{run.lines_added}</span>
          <span className="text-rose-400">-{run.lines_removed}</span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <a
            href={api.patchDownloadUrl(run.id)}
            download={`implementation-${run.id}.patch`}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700"
          >
            <Download className="w-3.5 h-3.5 text-cyan-400" />
            .patch
          </a>
          <a
            href={api.zipDownloadUrl(run.id)}
            download={`modified-project-${run.id}.zip`}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700"
          >
            <FileArchive className="w-3.5 h-3.5 text-violet-400" />
            modified-project.zip
          </a>
          <a
            href={api.reportDownloadUrl(run.id)}
            download={`execution-report-${run.id}.json`}
            className="inline-flex items-center gap-1.5 text-xs font-medium px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700"
          >
            <FileJson className="w-3.5 h-3.5 text-emerald-400" />
            report.json
          </a>
        </div>
      </div>

      <div className="flex-1 overflow-auto bg-slate-950 p-3 font-mono text-xs leading-5">
        {lines.map((line, idx) => {
          let cls = "text-slate-300";
          if (line.startsWith("+++") || line.startsWith("---")) {
            cls = "text-slate-400 font-semibold";
          } else if (line.startsWith("+")) {
            cls = "bg-emerald-950/60 text-emerald-300";
          } else if (line.startsWith("-")) {
            cls = "bg-rose-950/60 text-rose-300";
          } else if (line.startsWith("@@")) {
            cls = "bg-cyan-950/40 text-cyan-300";
          } else if (line.startsWith("diff --git")) {
            cls = "text-amber-300 font-semibold pt-2";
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
