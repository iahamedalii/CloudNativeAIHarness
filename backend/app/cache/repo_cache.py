"""Bare-mirror Git Repository Cache + Safe ZIP Upload Ingestion.

Supports:
1. Public/private Git URLs (cached via bare git mirrors for <5s startup).
2. Bundled `sample://local` repository.
3. Uploaded `.zip` project archives (validated against path traversal, symlinks, and zip bombs).
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import shutil
import stat
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_ZIP_FILES = 2000
MAX_ZIP_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb guard


@dataclass
class PreparedRepo:
    workspace_path: Path
    cache_hit: bool
    prepare_ms: float
    base_commit: str


class RepoCacheManager:
    def __init__(self, cache_dir: Path, workspace_root: Path, sample_repo_path: Path):
        self.cache_dir = cache_dir
        self.workspace_root = workspace_root
        self.sample_repo_path = sample_repo_path
        self.mirrors_dir = self.cache_dir / "mirrors"
        self.mirrors_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_root.mkdir(parents=True, exist_ok=True)
        self._repo_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, key: str) -> asyncio.Lock:
        if key not in self._repo_locks:
            self._repo_locks[key] = asyncio.Lock()
        return self._repo_locks[key]

    @staticmethod
    def _repo_key(repo_url: str) -> str:
        return hashlib.sha256(repo_url.strip().encode("utf-8")).hexdigest()[:16]

    async def _run_git(self, args: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(cwd) if cwd else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        return proc.returncode or 0, stdout.decode("utf-8", errors="replace"), stderr.decode("utf-8", errors="replace")

    async def _build_bare_mirror_from_dir(self, source_dir: Path, mirror_path: Path) -> None:
        staging_dir = self.cache_dir / f"_staging_{uuid.uuid4().hex[:8]}"
        if staging_dir.exists():
            shutil.rmtree(staging_dir)
        shutil.copytree(source_dir, staging_dir, ignore=shutil.ignore_patterns(".git", "__pycache__"))

        await self._run_git(["init", "-b", "main"], cwd=staging_dir)
        await self._run_git(["config", "user.email", "harness@coding-agent.local"], cwd=staging_dir)
        await self._run_git(["config", "user.name", "Coding Harness"], cwd=staging_dir)
        await self._run_git(["add", "."], cwd=staging_dir)
        rc, _, err = await self._run_git(["commit", "-m", "Initial repository snapshot"], cwd=staging_dir)
        if rc != 0:
            shutil.rmtree(staging_dir, ignore_errors=True)
            raise RuntimeError(f"Failed to commit repository staging: {err}")

        rc, _, err = await self._run_git(["clone", "--bare", str(staging_dir), str(mirror_path)])
        shutil.rmtree(staging_dir, ignore_errors=True)
        if rc != 0:
            raise RuntimeError(f"Failed to create bare mirror: {err}")

    @staticmethod
    def _safe_extract_zip(zip_bytes: bytes, dest_dir: Path) -> None:
        """Safely extract a ZIP archive, blocking path traversal, symlinks, and zip bombs."""
        try:
            zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
        except zipfile.BadZipFile as exc:
            raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

        with zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_FILES:
                raise ValueError(f"ZIP archive exceeds maximum file limit ({MAX_ZIP_FILES}).")

            total_size = 0
            dest_resolved = dest_dir.resolve()

            for info in infos:
                # Reject symlinks
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ValueError(f"Symlink blocked in ZIP archive: {info.filename}")

                # Reject absolute paths or traversal
                if info.filename.startswith("/") or "\\" in info.filename:
                    raise ValueError(f"Unsafe path in ZIP archive: {info.filename}")

                target = (dest_resolved / info.filename).resolve()
                if not str(target).startswith(str(dest_resolved)):
                    raise ValueError(f"Path traversal blocked in ZIP archive: {info.filename}")

                total_size += info.file_size
                if total_size > MAX_ZIP_UNCOMPRESSED_BYTES:
                    raise ValueError("ZIP archive exceeds 50 MB uncompressed safety limit (zip-bomb guard).")

            # Extract safely file-by-file
            for info in infos:
                if info.is_dir():
                    (dest_resolved / info.filename).mkdir(parents=True, exist_ok=True)
                    continue
                target = (dest_resolved / info.filename).resolve()
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)

        # If archive contained a single top-level wrapper folder, unwrap it cleanly
        entries = [p for p in dest_dir.iterdir() if p.name != "__MACOSX"]
        if len(entries) == 1 and entries[0].is_dir():
            wrapper = entries[0]
            for child in list(wrapper.iterdir()):
                shutil.move(str(child), str(dest_dir / child.name))
            shutil.rmtree(wrapper, ignore_errors=True)

    async def ingest_zip_upload(self, filename: str, zip_bytes: bytes) -> str:
        """Validate, safely extract, and commit a ZIP upload into a bare git mirror.

        Returns a synthetic `zip://<id>/<safe_name>` repo_url usable by `prepare_workspace`.
        """
        safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in (filename or "upload.zip"))[:60]
        repo_url = f"zip://{uuid.uuid4().hex[:8]}/{safe_name}"
        key = self._repo_key(repo_url)
        mirror_path = self.mirrors_dir / f"{key}.git"
        extract_dir = self.cache_dir / f"_zip_{key}"

        if extract_dir.exists():
            shutil.rmtree(extract_dir)
        extract_dir.mkdir(parents=True, exist_ok=True)

        try:
            await asyncio.to_thread(self._safe_extract_zip, zip_bytes, extract_dir)
            await self._build_bare_mirror_from_dir(extract_dir, mirror_path)
        finally:
            shutil.rmtree(extract_dir, ignore_errors=True)

        return repo_url

    async def _ensure_sample_bare_mirror(self, mirror_path: Path) -> bool:
        if mirror_path.exists():
            return True
        await self._build_bare_mirror_from_dir(self.sample_repo_path, mirror_path)
        return False

    async def _ensure_remote_bare_mirror(self, repo_url: str, mirror_path: Path) -> bool:
        if mirror_path.exists():
            await self._run_git(["remote", "update", "--prune"], cwd=mirror_path)
            return True

        rc, _, err = await self._run_git(["clone", "--mirror", repo_url, str(mirror_path)])
        if rc != 0:
            raise RuntimeError(f"Failed to clone repository '{repo_url}': {err}")
        return False

    async def prepare_workspace(self, run_id: str, repo_url: str, branch: str = "main") -> PreparedRepo:
        """Materialize an isolated git workspace for a single agent run using the bare mirror cache."""
        start = time.perf_counter()
        key = self._repo_key(repo_url)
        mirror_path = self.mirrors_dir / f"{key}.git"
        workspace_path = self.workspace_root / f"run_{run_id}"

        if workspace_path.exists():
            shutil.rmtree(workspace_path)

        async with self._get_lock(key):
            if repo_url == "sample://local":
                cache_hit = await self._ensure_sample_bare_mirror(mirror_path)
            elif repo_url.startswith("zip://"):
                if not mirror_path.exists():
                    raise RuntimeError(f"Uploaded ZIP mirror not found for {repo_url}")
                cache_hit = True
            else:
                cache_hit = await self._ensure_remote_bare_mirror(repo_url, mirror_path)

        rc, _, err = await self._run_git(["clone", str(mirror_path), str(workspace_path)])
        if rc != 0:
            raise RuntimeError(f"Failed to clone workspace from mirror: {err}")

        await self._run_git(["checkout", branch], cwd=workspace_path)
        await self._run_git(["config", "user.email", "agent@coding-harness.local"], cwd=workspace_path)
        await self._run_git(["config", "user.name", f"Agent-{run_id[:6]}"], cwd=workspace_path)

        _, commit_out, _ = await self._run_git(["rev-parse", "--short", "HEAD"], cwd=workspace_path)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)

        return PreparedRepo(
            workspace_path=workspace_path,
            cache_hit=cache_hit,
            prepare_ms=elapsed_ms,
            base_commit=commit_out.strip() or "HEAD",
        )

    async def cleanup_workspace(self, workspace_path: Path) -> None:
        if workspace_path.exists():
            await asyncio.to_thread(shutil.rmtree, workspace_path, True)
