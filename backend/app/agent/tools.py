"""Permissioned Tool Registry with workspace jailing and full audit trail.

Enforces least-privilege role permissions:
- REPOSITORY_ANALYST : read-only (list_files, read_file, search_code)
- CODING_AGENT       : read + write (list_files, read_file, search_code, create_file, edit_file, delete_file)
- TESTING_AGENT      : execution (list_files, run_tests, execute_command)
- REVIEW_AGENT       : read-only evidence (inspect_diff, read_file)
"""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from app.db import Database
from app.models import AgentPhase, AgentRole, EventType, ToolAuditRecord
from app.sandbox.base import CommandResult, OutputCallback, SandboxDriver, SandboxHandle
from app.streaming.event_bus import EventBus

ROLE_PERMISSIONS: dict[AgentRole, set[str]] = {
    AgentRole.REPOSITORY_ANALYST: {"list_files", "read_file", "search_code"},
    AgentRole.CODING_AGENT: {
        "list_files",
        "read_file",
        "search_code",
        "create_file",
        "edit_file",
        "delete_file",
    },
    AgentRole.TESTING_AGENT: {"list_files", "run_tests", "execute_command"},
    AgentRole.REVIEW_AGENT: {"inspect_diff", "read_file"},
}


class ToolRegistry:
    """Controlled, role-permissioned tool gateway for a single agent run."""

    def __init__(
        self,
        run_id: str,
        driver: SandboxDriver,
        handle: SandboxHandle,
        db: Database,
        event_bus: EventBus,
        get_phase: Callable[[], AgentPhase],
    ):
        self.run_id = run_id
        self.driver = driver
        self.handle = handle
        self.db = db
        self.event_bus = event_bus
        self.get_phase = get_phase
        self.root = handle.workspace_path.resolve()

    def _safe_path(self, rel_path: str) -> Path:
        target = (self.root / rel_path).resolve()
        if not str(target).startswith(str(self.root)):
            raise ValueError(f"Path traversal blocked: {rel_path}")
        return target

    async def _record_audit(
        self,
        role: AgentRole,
        tool_name: str,
        arguments: dict[str, Any],
        allowed: bool,
        ok: bool,
        duration_ms: float,
        summary: str,
    ) -> None:
        record = ToolAuditRecord(
            id=uuid.uuid4().hex[:10],
            run_id=self.run_id,
            role=role,
            tool_name=tool_name,
            arguments=arguments,
            allowed=allowed,
            ok=ok,
            duration_ms=round(duration_ms, 2),
            summary=summary,
        )
        await asyncio.to_thread(self.db.save_tool_audit, record)
        await self.event_bus.emit(
            self.run_id,
            EventType.TOOL_AUDIT,
            self.get_phase(),
            {
                "id": record.id,
                "role": role.value,
                "tool_name": tool_name,
                "arguments": arguments,
                "allowed": allowed,
                "ok": ok,
                "duration_ms": record.duration_ms,
                "summary": summary,
            },
        )

    async def _check_permission(self, role: AgentRole, tool_name: str, args: dict[str, Any]) -> None:
        allowed_tools = ROLE_PERMISSIONS.get(role, set())
        if tool_name not in allowed_tools:
            await self._record_audit(
                role=role,
                tool_name=tool_name,
                arguments=args,
                allowed=False,
                ok=False,
                duration_ms=0.0,
                summary=f"Permission denied: {role.value} cannot invoke {tool_name}",
            )
            raise PermissionError(f"Role {role.value} is not permitted to invoke tool '{tool_name}'")

    async def list_files(self, role: AgentRole, max_files: int = 120) -> list[str]:
        args = {"max_files": max_files}
        await self._check_permission(role, "list_files", args)
        t0 = time.perf_counter()
        files: list[str] = []
        for path in sorted(self.root.rglob("*")):
            if ".git" in path.parts or "__pycache__" in path.parts or "node_modules" in path.parts:
                continue
            if path.is_file():
                files.append(str(path.relative_to(self.root)))
                if len(files) >= max_files:
                    break
        await self._record_audit(
            role, "list_files", args, True, True, (time.perf_counter() - t0) * 1000.0, f"Indexed {len(files)} files"
        )
        return files

    async def read_file(self, role: AgentRole, rel_path: str, max_chars: int = 24000) -> str:
        args = {"path": rel_path}
        await self._check_permission(role, "read_file", args)
        t0 = time.perf_counter()
        target = self._safe_path(rel_path)
        if not target.exists():
            await self._record_audit(
                role, "read_file", args, True, False, (time.perf_counter() - t0) * 1000.0, f"Not found: {rel_path}"
            )
            raise FileNotFoundError(f"File not found: {rel_path}")
        content = target.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            content = content[:max_chars] + "\n... [truncated]"
        await self._record_audit(
            role,
            "read_file",
            args,
            True,
            True,
            (time.perf_counter() - t0) * 1000.0,
            f"Read {len(content)} chars from {rel_path}",
        )
        return content

    async def search_code(self, role: AgentRole, query: str, max_hits: int = 25) -> list[str]:
        args = {"query": query}
        await self._check_permission(role, "search_code", args)
        t0 = time.perf_counter()
        hits: list[str] = []
        q = query.lower()
        for path in sorted(self.root.rglob("*")):
            if ".git" in path.parts or "__pycache__" in path.parts or not path.is_file():
                continue
            try:
                for lineno, line in enumerate(path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1):
                    if q in line.lower():
                        hits.append(f"{path.relative_to(self.root)}:{lineno}: {line.strip()[:120]}")
                        if len(hits) >= max_hits:
                            break
            except Exception:
                continue
            if len(hits) >= max_hits:
                break
        await self._record_audit(
            role, "search_code", args, True, True, (time.perf_counter() - t0) * 1000.0, f"Found {len(hits)} matches"
        )
        return hits

    async def edit_file(self, role: AgentRole, rel_path: str, content: str) -> int:
        target = self._safe_path(rel_path)
        tool_name = "edit_file" if target.exists() else "create_file"
        args = {"path": rel_path, "lines": len(content.splitlines())}
        await self._check_permission(role, tool_name, args)
        t0 = time.perf_counter()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        line_count = len(content.splitlines())
        await self._record_audit(
            role,
            tool_name,
            args,
            True,
            True,
            (time.perf_counter() - t0) * 1000.0,
            f"Wrote {line_count} lines to {rel_path}",
        )
        return line_count

    async def delete_file(self, role: AgentRole, rel_path: str) -> None:
        args = {"path": rel_path}
        await self._check_permission(role, "delete_file", args)
        t0 = time.perf_counter()
        target = self._safe_path(rel_path)
        if target.exists() and target.is_file():
            target.unlink()
        await self._record_audit(
            role, "delete_file", args, True, True, (time.perf_counter() - t0) * 1000.0, f"Deleted {rel_path}"
        )

    async def run_tests(
        self,
        role: AgentRole,
        command: str,
        timeout: int = 60,
        on_output: Optional[OutputCallback] = None,
    ) -> CommandResult:
        args = {"command": command, "timeout": timeout}
        await self._check_permission(role, "run_tests", args)
        res = await self.driver.exec(self.handle, command, timeout=timeout, on_output=on_output)
        await self._record_audit(
            role,
            "run_tests",
            args,
            True,
            res.exit_code == 0,
            res.duration_ms,
            f"Exit code {res.exit_code} in {res.duration_ms:.0f}ms",
        )
        return res

    async def inspect_diff(self, role: AgentRole) -> tuple[str, int, int, int]:
        """Return (unified_diff, files_changed, lines_added, lines_removed)."""
        args: dict[str, Any] = {}
        await self._check_permission(role, "inspect_diff", args)
        t0 = time.perf_counter()
        res = await self.driver.exec(
            self.handle, "git -c safe.directory=/workspace diff --unified=3", timeout=20
        )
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
        await self._record_audit(
            role,
            "inspect_diff",
            args,
            True,
            bool(diff_text),
            (time.perf_counter() - t0) * 1000.0,
            f"{files_changed} file(s) changed (+{lines_added} / -{lines_removed})",
        )
        return diff_text, files_changed, lines_added, lines_removed
