"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


def _env_bool(key: str, default: bool) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    max_concurrent_agents: int
    max_agent_iterations: int
    agent_timeout_seconds: int
    sandbox_driver: str
    sandbox_image: str
    sandbox_cpu_limit: str
    sandbox_memory_limit: str
    sandbox_pids_limit: int
    sandbox_network_disabled: bool
    cache_dir: Path
    workspace_root: Path
    db_path: Path
    sample_repo_path: Path
    llm_provider: str
    groq_api_key: str
    groq_model: str
    gemini_api_key: str
    gemini_model: str
    openai_api_key: str
    openai_model: str
    anthropic_api_key: str
    anthropic_model: str
    cors_origins: list[str]

    @classmethod
    def from_env(cls) -> "Settings":
        project_root = Path(__file__).resolve().parents[2]
        default_sample = project_root / "sample_repo"
        return cls(
            max_concurrent_agents=max(1, int(os.getenv("MAX_CONCURRENT_AGENTS", "5"))),
            max_agent_iterations=max(1, int(os.getenv("MAX_AGENT_ITERATIONS", "3"))),
            agent_timeout_seconds=max(30, int(os.getenv("AGENT_TIMEOUT_SECONDS", "300"))),
            sandbox_driver=os.getenv("SANDBOX_DRIVER", "docker").strip().lower(),
            sandbox_image=os.getenv("SANDBOX_IMAGE", "coding-harness-sandbox:latest").strip(),
            sandbox_cpu_limit=os.getenv("SANDBOX_CPU_LIMIT", "1.0").strip(),
            sandbox_memory_limit=os.getenv("SANDBOX_MEMORY_LIMIT", "1g").strip(),
            sandbox_pids_limit=int(os.getenv("SANDBOX_PIDS_LIMIT", "128")),
            sandbox_network_disabled=_env_bool("SANDBOX_NETWORK_DISABLED", True),
            cache_dir=Path(os.getenv("CACHE_DIR", str(project_root / ".harness_cache"))).resolve(),
            workspace_root=Path(os.getenv("WORKSPACE_ROOT", str(project_root / ".harness_workspaces"))).resolve(),
            db_path=Path(os.getenv("DB_PATH", str(project_root / ".harness_data" / "harness.db"))).resolve(),
            sample_repo_path=Path(os.getenv("SAMPLE_REPO_PATH", str(default_sample))).resolve(),
            llm_provider=os.getenv("LLM_PROVIDER", "demo").strip().lower(),
            groq_api_key=os.getenv("GROQ_API_KEY", "").strip(),
            groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip(),
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
            openai_api_key=os.getenv("OPENAI_API_KEY", "").strip(),
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o").strip(),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022").strip(),
            cors_origins=[
                origin.strip()
                for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:3000").split(",")
                if origin.strip()
            ],
        )


settings = Settings.from_env()
