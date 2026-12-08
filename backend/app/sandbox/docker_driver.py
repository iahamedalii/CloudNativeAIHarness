"""Isolated Docker container sandbox driver using a prebuilt base image."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Optional

from app.config import Settings
from app.sandbox.base import CommandResult, OutputCallback, SandboxDriver, SandboxHandle


class DockerSandboxDriver(SandboxDriver):
    name = "docker"

    def __init__(self, cfg: Settings):
        self.cfg = cfg

    @staticmethod
    async def is_available() -> bool:
        try:
            proc = await asyncio.create_subprocess_exec(
                "docker",
                "info",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            await asyncio.wait_for(proc.communicate(), timeout=5)
            return proc.returncode == 0
        except Exception:
            return False

    async def start(self, run_id: str, workspace_path: Path) -> SandboxHandle:
        start_ts = time.perf_counter()
        container_name = f"harness-agent-{run_id[:10]}"

        cmd = [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            container_name,
            "--cpus",
            self.cfg.sandbox_cpu_limit,
            "--memory",
            self.cfg.sandbox_memory_limit,
            "--pids-limit",
            str(self.cfg.sandbox_pids_limit),
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
            "-v",
            f"{workspace_path}:/workspace",
            "-w",
            "/workspace",
        ]
        if self.cfg.sandbox_network_disabled:
            cmd.extend(["--network", "none"])

        cmd.extend([self.cfg.sandbox_image, "sleep", "infinity"])

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        if proc.returncode != 0:
            err_msg = stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(
                f"Docker sandbox start failed (image={self.cfg.sandbox_image}): {err_msg}"
            )

        container_id = stdout.decode("utf-8", errors="replace").strip()[:12]
        boot_ms = round((time.perf_counter() - start_ts) * 1000.0, 2)
        return SandboxHandle(
            sandbox_id=container_id or container_name,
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
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "exec",
            handle.sandbox_id,
            "bash",
            "-lc",
            command,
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
        proc = await asyncio.create_subprocess_exec(
            "docker",
            "rm",
            "-f",
            handle.sandbox_id,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.communicate()
