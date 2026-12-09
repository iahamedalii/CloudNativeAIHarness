import React, { useState } from "react";
import { X, Play, GitBranch, Upload, GitFork } from "lucide-react";
import { TaskCreatePayload } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onSubmit: (payload: TaskCreatePayload) => Promise<void>;
  onUploadZip: (formData: FormData) => Promise<void>;
}

export const LaunchModal: React.FC<Props> = ({ open, onClose, onSubmit, onUploadZip }) => {
  const [sourceMode, setSourceMode] = useState<"git" | "zip">("git");
  const [title, setTitle] = useState("Fix calculator & interval scheduler");
  const [repoUrl, setRepoUrl] = useState("sample://local");
  const [branch, setBranch] = useState("main");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [testCommand, setTestCommand] = useState("");
  const [prompt, setPrompt] = useState(
    "Fix compound_interest and safe_divide in src/calculator.py, and fix merge_intervals in src/scheduler.py so both unit test suites pass."
  );
  const [fanout, setFanout] = useState(false);
  const [maxSubtasks, setMaxSubtasks] = useState<number>(2);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setSubmitting(true);
    try {
      if (sourceMode === "zip") {
        if (!zipFile) {
          setFormError("Please select a .zip archive to upload.");
          setSubmitting(false);
          return;
        }
        const fd = new FormData();
        fd.append("file", zipFile);
        fd.append("title", title);
        fd.append("prompt", prompt);
        fd.append("test_command", testCommand);
        fd.append("require_approval", "true");
        fd.append("fanout", fanout ? "true" : "false");
        fd.append("max_subtasks", String(maxSubtasks));
        await onUploadZip(fd);
      } else {
        await onSubmit({
          title,
          repo_url: repoUrl,
          branch,
          test_command: testCommand,
          prompt,
          require_approval: true,
          fanout,
          max_subtasks: maxSubtasks,
        });
      }
      onClose();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to launch task.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
      <div className="bg-white dark:bg-[#181a20] border border-[#dedad0] dark:border-[#2c303a] rounded-xl w-full max-w-xl shadow-lg">
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-[#ece9e0] dark:border-[#262a32]">
          <h2 className="text-base font-semibold text-[#18181b] dark:text-zinc-100">
            Launch Autonomous Coding Task
          </h2>
          <button
            onClick={onClose}
            className="text-[#7c7970] dark:text-zinc-400 hover:text-[#18181b] dark:hover:text-zinc-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          <div className="grid grid-cols-2 gap-1.5 bg-[#f4f2ec] dark:bg-[#121419] p-1 rounded-lg border border-[#e4e1d8] dark:border-[#262a32]">
            <button
              type="button"
              onClick={() => setSourceMode("git")}
              className={`inline-flex items-center justify-center gap-1.5 py-1.5 rounded-md text-xs font-medium transition-colors ${
                sourceMode === "git"
                  ? "bg-white dark:bg-[#252932] text-[#18181b] dark:text-zinc-100 shadow-sm"
                  : "text-[#706d65] dark:text-zinc-400 hover:text-[#18181b] dark:hover:text-zinc-200"
              }`}
            >
              <GitBranch className="w-3.5 h-3.5" />
              GitHub URL / Sample
            </button>
            <button
              type="button"
              onClick={() => setSourceMode("zip")}
              className={`inline-flex items-center justify-center gap-1.5 py-1.5 rounded-md text-xs font-medium transition-colors ${
                sourceMode === "zip"
                  ? "bg-white dark:bg-[#252932] text-[#18181b] dark:text-zinc-100 shadow-sm"
                  : "text-[#706d65] dark:text-zinc-400 hover:text-[#18181b] dark:hover:text-zinc-200"
              }`}
            >
              <Upload className="w-3.5 h-3.5" />
              Upload Project .ZIP
            </button>
          </div>

          {formError && (
            <div className="px-3 py-2 rounded-md bg-red-50 dark:bg-red-500/15 border border-red-200 dark:border-red-500/40 text-red-700 dark:text-red-300 text-xs">
              {formError}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
              Task Title
            </label>
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-sm text-[#18181b] dark:text-zinc-100 focus:outline-none focus:border-[#18181b] dark:focus:border-zinc-400"
            />
          </div>

          {sourceMode === "git" ? (
            <div className="grid grid-cols-3 gap-3">
              <div className="col-span-2">
                <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
                  Repository URL (or <code>sample://local</code>)
                </label>
                <input
                  type="text"
                  required
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-sm font-mono text-[#18181b] dark:text-zinc-100 focus:outline-none focus:border-[#18181b] dark:focus:border-zinc-400"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
                  Branch
                </label>
                <input
                  type="text"
                  required
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-sm font-mono text-[#18181b] dark:text-zinc-100 focus:outline-none focus:border-[#18181b] dark:focus:border-zinc-400"
                />
              </div>
            </div>
          ) : (
            <div>
              <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
                Project Archive (.zip — validated against path traversal, symlinks &amp; zip bombs)
              </label>
              <input
                type="file"
                accept=".zip"
                required
                onChange={(e) => setZipFile(e.target.files?.[0] || null)}
                className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-xs text-[#57544d] dark:text-zinc-300 file:mr-3 file:py-1 file:px-3 file:rounded file:border-0 file:text-xs file:font-medium file:bg-[#18181b] dark:file:bg-zinc-100 file:text-white dark:file:text-zinc-950 hover:file:bg-[#27272a] dark:hover:file:bg-white"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
              Test Command{" "}
              <span className="font-normal text-[#7c7970] dark:text-zinc-400">
                (optional — auto-detects if blank; chain multiple with <code>&amp;&amp;</code>)
              </span>
            </label>
            <input
              type="text"
              value={testCommand}
              placeholder="Auto-detect (pytest, unittest, npm test...)"
              onChange={(e) => setTestCommand(e.target.value)}
              className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-sm font-mono text-[#18181b] dark:text-zinc-100 placeholder:text-[#9c988e] dark:placeholder:text-zinc-500 focus:outline-none focus:border-[#18181b] dark:focus:border-zinc-400"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-[#57544d] dark:text-zinc-300 mb-1">
              Agent Prompt / Issue
            </label>
            <textarea
              required
              rows={3}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              className="w-full bg-[#faf9f6] dark:bg-[#121419] border border-[#dcd8cd] dark:border-[#30343f] rounded-md px-3 py-2 text-sm text-[#18181b] dark:text-zinc-100 focus:outline-none focus:border-[#18181b] dark:focus:border-zinc-400"
            />
          </div>

          <div className="bg-[#faf9f6] dark:bg-[#1e2129] border border-[#e4e1d8] dark:border-[#2c303a] rounded-lg p-3 flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex items-start gap-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={fanout}
                onChange={(e) => setFanout(e.target.checked)}
                className="mt-0.5 accent-[#18181b] dark:accent-zinc-100"
              />
              <div>
                <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#18181b] dark:text-zinc-100">
                  <GitFork className="w-3.5 h-3.5 text-amber-700 dark:text-amber-400" />
                  Planner Fan-Out (Multi-Agent Split)
                </div>
                <div className="text-xs text-[#706d65] dark:text-zinc-400 mt-0.5">
                  Decompose 1 task into parallel worker subtasks, merge patches, and verify together.
                </div>
              </div>
            </label>

            {fanout && (
              <div className="flex items-center gap-1.5 text-xs font-mono">
                <span className="text-[#706d65] dark:text-zinc-400">Subtasks:</span>
                {[2, 3].map((n) => (
                  <button
                    key={n}
                    type="button"
                    onClick={() => setMaxSubtasks(n)}
                    className={`px-2 py-0.5 rounded border ${
                      maxSubtasks === n
                        ? "bg-[#18181b] dark:bg-zinc-100 text-white dark:text-zinc-950 border-[#18181b] dark:border-zinc-100 font-semibold"
                        : "bg-white dark:bg-[#22252d] text-[#57544d] dark:text-zinc-300 border-[#dcd8cd] dark:border-[#343844] hover:text-[#18181b] dark:hover:text-zinc-100"
                    }`}
                  >
                    {n}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-1.5 text-xs font-medium text-[#706d65] dark:text-zinc-400 hover:text-[#18181b] dark:hover:text-zinc-100 rounded-md"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 text-xs font-semibold bg-[#18181b] dark:bg-zinc-100 hover:bg-[#27272a] dark:hover:bg-white text-white dark:text-zinc-950 rounded-md disabled:opacity-50"
            >
              <Play className="w-3.5 h-3.5" />
              {submitting ? "Launching..." : fanout ? `Launch Fan-Out (${maxSubtasks}x)` : "Launch Agent"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
