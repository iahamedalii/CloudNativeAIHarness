"""Abstract SandboxDriver interface for isolated agent execution."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Optional


OutputCallback = Callable[[str, str], Awaitable[None]]  # (stream: "stdout"|"stderr", chunk: str)


@dataclass
class SandboxHandle:
    sandbox_id: str
    driver: str
    workspace_path: Path
    boot_ms: float


@dataclass
class CommandResult:
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: float


class SandboxDriver(ABC):
    name: str = "base"

    @abstractmethod
    async def start(self, run_id: str, workspace_path: Path) -> SandboxHandle:
        """Start an isolated sandbox environment mounted to workspace_path."""

    @abstractmethod
    async def exec(
        self,
        handle: SandboxHandle,
        command: str,
        timeout: int = 60,
        on_output: Optional[OutputCallback] = None,
    ) -> CommandResult:
        """Execute a shell command inside the sandbox, streaming output via on_output."""

    @abstractmethod
    async def stop(self, handle: SandboxHandle) -> None:
        """Terminate and remove the sandbox environment."""
