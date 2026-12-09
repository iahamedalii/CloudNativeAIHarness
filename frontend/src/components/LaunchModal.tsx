import React, { useState } from "react";
import { X, Play, GitBranch, Upload } from "lucide-react";
import { TaskCreatePayload } from "../types";

interface Props {
  open: boolean;
  onClose: () => void;
  onSubmit: (payload: TaskCreatePayload) => Promise<void>;
  onUploadZip: (formData: FormData) => Promise<void>;
}

export const LaunchModal: React.FC<Props> = ({ open, onClose, onSubmit, onUploadZip }) => {
  const [sourceMode, setSourceMode] = useState<"git" | "zip">("git");
  const [title, setTitle] = useState("Fix calculator compound interest");
  const [repoUrl, setRepoUrl] = useState("sample://local");
  const [branch, setBranch] = useState("main");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [testCommand, setTestCommand] = useState(
    "python3 -m unittest tests/test_calculator.py -v"
  );
  const [prompt, setPrompt] = useState(
    "Fix compound_interest and safe_divide in src/calculator.py so all unit tests pass."
  );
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
        await onUploadZip(fd);
      } else {
        await onSubmit({
          title,
          repo_url: repoUrl,
          branch,
          test_command: testCommand,
          prompt,
          require_approval: true,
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
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-slate-900 border border-slate-700 rounded-2xl w-full max-w-xl shadow-2xl">
        <div className="flex items-center justify-between px-5 py-4 border-b border-slate-800">
          <h2 className="text-base font-semibold text-slate-100">Launch Autonomous Coding Agent</h2>
          <button onClick={onClose} className="text-slate-400 hover:text-slate-200">
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {/* Source Mode Toggle: Git URL vs ZIP Upload */}
          <div className="grid grid-cols-2 gap-2 bg-slate-950 p-1 rounded-xl border border-slate-800">
            <button
              type="button"
              onClick={() => setSourceMode("git")}
              className={`inline-flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                sourceMode === "git"
                  ? "bg-slate-800 text-cyan-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <GitBranch className="w-3.5 h-3.5" />
              GitHub URL / Sample
            </button>
            <button
              type="button"
              onClick={() => setSourceMode("zip")}
              className={`inline-flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                sourceMode === "zip"
                  ? "bg-slate-800 text-cyan-300"
                  : "text-slate-400 hover:text-slate-200"
              }`}
            >
              <Upload className="w-3.5 h-3.5" />
              Upload Project .ZIP
            </button>
          </div>

          {formError && (
            <div className="px-3 py-2 rounded-lg bg-rose-950/70 border border-rose-800 text-rose-200 text-xs">
              {formError}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Task Title</label>
            <input
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
            />
          </div>

          {sourceMode === "git" ? (
            <div className="grid grid-cols-3 gap-3">
              <div className="col-span-2">
                <label className="block text-xs font-medium text-slate-400 mb-1">
                  Repository URL (or <code>sample://local</code>)
                </label>
                <input
                  type="text"
                  required
                  value={repoUrl}
                  onChange={(e) => setRepoUrl(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-cyan-500"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-slate-400 mb-1">Branch</label>
                <input
                  type="text"
                  required
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-cyan-500"
                />
              </div>
            </div>
          ) : (
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">
                Project Archive (.zip — validated against path traversal, symlinks & zip bombs)
              </label>
              <input
                type="file"
                accept=".zip"
                required
                onChange={(e) => setZipFile(e.target.files?.[0] || null)}
                className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-xs text-slate-300 file:mr-3 file:py-1 file:px-3 file:rounded-md file:border-0 file:text-xs file:font-medium file:bg-slate-800 file:text-cyan-300 hover:file:bg-slate-700"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Test Command</label>
            <input
              type="text"
              required
              value={testCommand}
              onChange={(e) => setTestCommand(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm font-mono text-slate-100 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-400 mb-1">Agent Prompt / Issue</label>
            <textarea
              required
              rows={4}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              className="w-full bg-slate-950 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-cyan-500"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-sm text-slate-300 hover:text-white rounded-lg"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium bg-cyan-500 hover:bg-cyan-400 text-slate-950 rounded-lg disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              {submitting ? "Launching..." : "Launch Agent"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
