"""Local isolated-directory subprocess sandbox driver (fallback when Docker is unavailable)."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Optional

from app.sandbox.base import CommandResult, OutputCallback, SandboxDriver, SandboxHandle


class LocalSandboxDriver(SandboxDriver):
    name = "local"

    async def start(self, run_id: str, workspace_path: Path) -> SandboxHandle:
        start_ts = time.perf_counter()
        workspace_path.mkdir(parents=True, exist_ok=True)
        boot_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return SandboxHandle(
            sandbox_id=f"local-{run_id[:10]}",
            driver=self.name,
            workspace_path=workspace_path,
            boot_ms=boot_ms,
        )

    async def exec(
        self,
        handle: SandboxHandle,
        command: str,
        timeout: int = 60,
        on_output: Optional[OutputCallback] = None,
    ) -> CommandResult:
        start_ts = time.perf_counter()
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(handle.workspace_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []

        async def _pump(stream: asyncio.StreamReader, kind: str, acc: list[str]) -> None:
            while True:
                line = await stream.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace")
                acc.append(text)
                if on_output:
                    await on_output(kind, text)

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    _pump(proc.stdout, "stdout", stdout_chunks),  # type: ignore[arg-type]
                    _pump(proc.stderr, "stderr", stderr_chunks),  # type: ignore[arg-type]
                    proc.wait(),
                ),
                timeout=timeout,
            )
            exit_code = proc.returncode if proc.returncode is not None else -1
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            timeout_msg = f"\n[sandbox] Command timed out after {timeout}s\n"
            stderr_chunks.append(timeout_msg)
            if on_output:
                await on_output("stderr", timeout_msg)
            exit_code = 124

        duration_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return CommandResult(
            command=command,
            exit_code=exit_code,
            stdout="".join(stdout_chunks),
            stderr="".join(stderr_chunks),
            duration_ms=duration_ms,
        )

    async def stop(self, handle: SandboxHandle) -> None:
        # Workspace cleanup is handled by RepoCacheManager
        return None
