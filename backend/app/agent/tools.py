"""Workspace & Sandbox tools available to the autonomous coding agent."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.sandbox.base import CommandResult, OutputCallback, SandboxDriver, SandboxHandle


class AgentToolbox:
    """Safe, workspace-jailed file and command tools for a single agent run."""

    def __init__(self, driver: SandboxDriver, handle: SandboxHandle):
        self.driver = driver
        self.handle = handle
        self.root = handle.workspace_path.resolve()

    def _safe_path(self, rel_path: str) -> Path:
        target = (self.root / rel_path).resolve()
        if not str(target).startswith(str(self.root)):
            raise ValueError(f"Path traversal blocked: {rel_path}")
        return target

    def list_files(self, max_files: int = 120) -> list[str]:
        files: list[str] = []
        for path in sorted(self.root.rglob("*")):
            if ".git" in path.parts or "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            if path.is_file():
                files.append(str(path.relative_to(self.root)))
                if len(files) >= max_files:
                    break
        return files

    def read_file(self, rel_path: str, max_chars: int = 24000) -> str:
        target = self._safe_path(rel_path)
        if not target.exists():
            raise FileNotFoundError(f"File not found: {rel_path}")
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            return content[:max_chars] + "\n... [truncated]"
        return content

    def write_file(self, rel_path: str, content: str) -> int:
        target = self._safe_path(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return len(content.splitlines())

    async def run_command(
        self,
        command: str,
        timeout: int = 60,
        on_output: Optional[OutputCallback] = None,
    ) -> CommandResult:
        return await self.driver.exec(self.handle, command, timeout=timeout, on_output=on_output)

    async def git_diff(self) -> tuple[str, int, int, int]:
        """Return (unified_diff, files_changed, lines_added, lines_removed)."""
        res = await self.driver.exec(self.handle, "git -c safe.directory=/workspace diff --unified=3", timeout=20)
        diff_text = res.stdout
        files_changed = 0
        lines_added = 0
        lines_removed = 0
        for line in diff_text.splitlines():
            if line.startswith("diff --git "):
                files_changed += 1
            elif line.startswith("+") and not line.startswith("+++"):
                lines_added += 1
            elif line.startswith("-") and not line.startswith("---"):
                lines_removed += 1
        return diff_text, files_changed, lines_added, lines_removed
