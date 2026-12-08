# Cloud-Native AI Coding Harness (4–5 Concurrent Agents)

A full-stack, production-structured AI coding-agent orchestration harness designed to run **4–5 concurrent autonomous coding agents** in isolated Docker sandboxes with **sub-5-second environment startup** and a **real-time React control plane**.

## Architecture Overview

| Resume Capability | Implementation in This Repo |
|---|---|
| **Concurrent Isolated Sandboxes (4–5 agents)** | `backend/app/orchestrator/manager.py` (`asyncio.Semaphore`) + `backend/app/sandbox/docker_driver.py` (hardened non-root containers with `--cpus`, `--memory`, `--pids-limit`, `--cap-drop=ALL`, `--network=none`) |
| **Autonomous Execution Loop** | `backend/app/agent/loop.py` (`PROVISIONING` → `ANALYZING` → `PLANNING` → `CODING` → `TESTING` → `SELF_HEALING` → `PATCH_DELIVERY`) |
| **<5s Startup via Prebuilt Images & Repo Caching** | `sandbox/Dockerfile` (prebuilt Python 3.11 + Node 20 + pytest/ruff/ripgrep) + `backend/app/cache/repo_cache.py` (bare Git mirror cache for millisecond local clones) |
| **React Control Plane with Live Streaming** | `backend/app/streaming/event_bus.py` (Server-Sent Events) + `frontend/src/` (Execution Trace, Agent Reasoning, Terminal Output, Syntax-Highlighted Diff Viewer) |

## Quick Start

1. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
2. Build the prebuilt sandbox image and start the stack:
   ```bash
   docker compose up --build
   ```
3. Open the Control Plane at `http://localhost:5173` and click **Launch 5 Concurrent Agents**.

For complete step-by-step setup, LLM API key configuration, benchmarking, cloud deployment, and scaling from 5 to 100+ agents, see **[USER_SETUP_AND_GUIDE.md](./USER_SETUP_AND_GUIDE.md)**.

## REST & Streaming API

- `GET /api/health` — Driver, LLM provider, and concurrency status
- `GET /api/metrics` — Active agents, queued tasks, average startup time, `<5s` SLA %, cache hit rate
- `GET /api/runs` — List all agent runs
- `POST /api/runs` — Launch a single coding agent task
- `POST /api/runs/batch` — Launch up to 20 tasks (bounded by `MAX_CONCURRENT_AGENTS`)
- `POST /api/demo/launch-5-agents` — Launch all 5 bundled `sample_repo` bug-fix agents concurrently
- `GET /api/runs/{run_id}/stream` — Live Server-Sent Events (SSE) stream for one agent
- `GET /api/runs/{run_id}/patch` — Download the generated unified `.patch` file
- `POST /api/runs/{run_id}/cancel` — Cancel a running or queued agent
