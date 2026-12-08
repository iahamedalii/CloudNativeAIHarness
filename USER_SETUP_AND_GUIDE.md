# User Setup, Execution & Deep-Dive Guide
## Cloud-Native AI Coding Harness (4–5 Concurrent Agents)

This guide explains **everything you need to do from your side**—step by step and in depth—to run, test, customize, benchmark, deploy, and present your **Cloud-Native AI Coding Harness**.

---

## 1. Step-by-Step Breakdown of the Original Project Architecture

The target project has four core engineering pillars. Here is how we broke the entire system down into a structured build plan and how each pillar maps to real code in your project:

### Pillar 1: Multi-Agent Orchestrator & Isolated Sandboxes (4–5 Concurrent Agents)
- **What it solves:** Running AI-generated code and tests directly on your host machine is unsafe and causes file/dependency collisions when multiple agents run at once.
- **How we built it:**
  - `backend/app/orchestrator/manager.py` uses an `asyncio.Semaphore(MAX_CONCURRENT_AGENTS)` (default `5`) so you can submit 5, 10, or 20 tasks and the harness executes up to 5 simultaneously while queuing the rest.
  - `backend/app/sandbox/docker_driver.py` spawns a dedicated, hardened Docker container per agent with strict isolation flags:
    - `--cpus 1.0` and `--memory 1g` (prevents a single runaway agent from starving the host)
    - `--pids-limit 128` (stops fork bombs)
    - `--cap-drop ALL` and `--security-opt no-new-privileges` (blocks privilege escalation)
    - `--network none` (blocks exfiltration or unauthorized outbound requests during test execution)
    - Runs as unprivileged user `agent` (UID 1000)
  - `backend/app/sandbox/local_driver.py` provides an automatic isolated-directory fallback if Docker isn't running yet, so you can develop and test the backend anywhere.

### Pillar 2: Autonomous Execution Loop (Analyze → Plan → Code → Test → Self-Heal → Patch)
- **What it solves:** A single LLM prompt rarely writes bug-free code on the first try. Real coding agents need a closed feedback loop against a real compiler/test runner.
- **How we built it (`backend/app/agent/loop.py`):**
  1. **`PROVISIONING`**: Acquires a concurrency slot, prepares the repo from cache, boots the sandbox, and records exact `startup_ms`.
  2. **`ANALYZING`**: Indexes the repository tree, selects relevant files, and runs the baseline test command to reproduce the failure.
  3. **`PLANNING`**: Sends repo context + failing test trace to the LLM (`Gemini`, `OpenAI`, `Anthropic`, or built-in `demo` engine) to diagnose the root cause and produce a structured edit plan.
  4. **`CODING`**: Applies surgical file updates inside the workspace-jailed `AgentToolbox` (`backend/app/agent/tools.py`), blocking any path traversal outside `/workspace`.
  5. **`TESTING`**: Re-runs the test suite inside the isolated container while streaming live stdout/stderr.
  6. **`SELF_HEALING`**: If tests still fail, feeds the new error output back to the LLM and iterates up to `MAX_AGENT_ITERATIONS` (default `3`).
  7. **`PATCH_DELIVERY`**: Generates a clean unified `git diff --unified=3`, computes file/line stats, persists the patch, and exposes a `.patch` download endpoint.

### Pillar 3: Sub-5-Second Environment Startup (Prebuilt Images + Repo Caching)
- **What it solves:** Cold-starting a container, installing Python/Node/pytest, and cloning a large repo from GitHub normally takes 30–90 seconds per agent.
- **How we built it:**
  - **Prebuilt Base Image (`sandbox/Dockerfile`):** Bakes Python 3.11, Node.js 20, `git`, `pytest`, `ruff`, `mypy`, and `ripgrep` into `coding-harness-sandbox:latest` ahead of time. Container boot drops to **~300–900ms**.
  - **Bare Git Mirror Cache (`backend/app/cache/repo_cache.py`):** The first agent to request a repository creates a bare mirror (`git clone --mirror`) in `CACHE_DIR/mirrors/`. Every subsequent agent (including concurrent agents 2–5) clones locally from that mirror in **~50–250ms** instead of downloading over the network.
  - **Per-Run Telemetry:** Every run records `repo_prepare_ms`, `sandbox_boot_ms`, `total_startup_ms`, and `cache_hit`, displayed in real time on the Metrics Bar (`<5s SLA %`).

### Pillar 4: React Control Plane with Live Streaming
- **What it solves:** When 5 agents run in parallel, plain terminal logs become unreadable. Engineers need structured live observability.
- **How we built it:**
  - `backend/app/streaming/event_bus.py` persists every event in SQLite (`backend/app/db.py`) and broadcasts it over **Server-Sent Events (SSE)** (`/api/runs/{run_id}/stream`), replaying full history when you switch between agents.
  - `frontend/src/` provides a dark-mode mission control dashboard with:
    - **Metrics Bar**: Active agents (`4 / 5`), avg startup time, `<5s` SLA %, cache hit rate, runtime stack.
    - **Live Agent List**: Real-time phase badges (`PROVISIONING` → `CODING` → `TESTING` → `DONE`), startup latency, diff stats, and cancel buttons.
    - **4-Tab Live Inspector**:
      1. **Execution Trace** (timeline + startup telemetry breakdown)
      2. **Agent Reasoning** (root-cause diagnosis + numbered action plans)
      3. **Terminal Output** (auto-scrolling live stdout/stderr stream)
      4. **Generated Changes** (syntax-highlighted unified git diff + `.patch` download)

---

## 2. Prerequisites (What You Need Installed on Your Machine)

Before running the project, ensure you have the following installed:

| Tool | Minimum Version | Why You Need It | Verify Command |
|---|---|---|---|
| **Docker Desktop** (or Docker Engine + Compose) | Docker 24+ | Runs isolated agent sandboxes + one-command stack | `docker --version && docker compose version` |
| **Git** | 2.30+ | Bare mirror caching and unified diff generation | `git --version` |
| **Python** | 3.11+ | Required only if running backend locally outside Docker | `python3 --version` |
| **Node.js & npm** | Node 18+ (20 recommended) | Required only if running React frontend locally outside Docker | `node --version && npm --version` |

### Hardware Guidelines for 4–5 Concurrent Agents
- **RAM:** Minimum **8 GB** (16 GB recommended). With `SANDBOX_MEMORY_LIMIT=1g`, 5 containers reserve up to 5 GB peak (usually ~150–300 MB each for Python tasks).
- **CPU:** 4+ logical cores recommended (`SANDBOX_CPU_LIMIT=1.0` per container).
- **Disk:** ~2.5 GB free for the prebuilt sandbox Docker image + backend/frontend images + repo caches.

---

## 3. Step-by-Step Setup & Launch Instructions

### Step 1: Unzip and Enter the Project Directory
```bash
unzip cloud-native-ai-coding-harness.zip
cd cloud-native-ai-coding-harness
```

### Step 2: Create Your `.env` File
```bash
cp .env.example .env
```
Leave `LLM_PROVIDER=demo` for your very first test run—this lets you verify the entire 5-agent stack, Docker isolation, repo caching, live SSE streaming, and real `git diff` generation **without spending any API credits**.

---

### Step 3 (Recommended): Run Everything with Docker Compose
This gives you **true Docker container isolation** for all 5 concurrent agents.

1. **Make sure Docker Desktop is running** (whale icon active in your menu bar / system tray).
2. **Build the prebuilt sandbox image and start the backend + frontend:**
   ```bash
   docker compose up --build
   ```
   - *First run only:* Building `coding-harness-sandbox:latest` takes ~60–90 seconds because it installs Python 3.11, Node 20, git, pytest, ruff, and mypy into the base image.
   - *Every subsequent run:* The image is already cached locally, so agent containers boot in **< 1–3 seconds**.
3. **Verify the services are up:**
   - Backend API health check: open `http://localhost:8000/api/health`
     You should see:
     ```json
     {"status":"ok","sandbox_driver":"docker","llm_provider":"demo","max_concurrent_agents":5}
     ```
   - React Control Plane UI: open `http://localhost:5173`

> **Linux note (Docker socket permissions):** If the backend logs `permission denied while trying to connect to the Docker daemon socket`, ensure your user is in the `docker` group (`sudo usermod -aG docker $USER` and log back in) or run Docker Desktop.

---

### Alternative Step 3 (Local Dev Mode — Without Docker Compose)
If you prefer running the FastAPI backend and Vite frontend directly on your host (for faster code edits while still optionally using Docker for sandboxes):

**Terminal 1 — Build the Sandbox Image (optional; if skipped, backend automatically falls back to `local` driver):**
```bash
docker build -t coding-harness-sandbox:latest ./sandbox
```

**Terminal 2 — Start the FastAPI Backend:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate        # On Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Terminal 3 — Start the React Control Plane:**
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## 4. Running Your First 5-Agent Parallel Demo

1. Open `http://localhost:5173`.
2. Click the cyan **`Launch 5 Concurrent Agents`** button in the top-right header.
3. Watch what happens in real time:
   - Five autonomous agents launch in parallel against the bundled `sample_repo/`—each fixing a different real bug:
     1. `src/calculator.py` — compound interest formula + zero-division guard
     2. `src/rate_limiter.py` — sliding window off-by-one + exact boundary eviction
     3. `src/cache.py` — LRU cache recency promotion + eviction order
     4. `src/parser.py` — CSV quoted-comma parser
     5. `src/scheduler.py` — unsorted & touching interval merging
   - **Observe the Metrics Bar:**
     - `Concurrent Agents` jumps to `5 / 5`
     - `Avg Startup Time` stays well under `5.00s` (`100% under 5s SLA`)
     - `Repo Cache Hit Rate` reaches `80%+` on the very first batch (Agent 1 builds the bare mirror; Agents 2–5 hit the warm cache) and `100%` on the second batch!
   - **Click any agent in the left sidebar** and inspect all 4 tabs:
     - **Execution Trace:** See exact `repo_prepare_ms` vs `sandbox_boot_ms`
     - **Agent Reasoning:** Read the root-cause diagnosis and action plan
     - **Terminal Output:** See the failing baseline `unittest` run followed by the green passing run
     - **Generated Changes:** Review the syntax-highlighted unified git diff and click **Download `.patch`**

---

## 5. Connecting a Real LLM (Gemini, OpenAI, or Anthropic) & Real GitHub Repos

Once the demo works, switch to a real LLM to solve arbitrary issues on real GitHub repositories.

### Step 1: Choose a Provider and Get an API Key
- **Google Gemini (Recommended — fast & generous free tier):** Get a key at [Google AI Studio](https://aistudio.google.com/apikey).
- **OpenAI:** Get a key at [OpenAI Platform](https://platform.openai.com/api-keys).
- **Anthropic:** Get a key at [Anthropic Console](https://console.anthropic.com/).

### Step 2: Update `.env`
Example for **Gemini**:
```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your_actual_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
MAX_CONCURRENT_AGENTS=4
```

Example for **OpenAI**:
```env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-...
OPENAI_MODEL=gpt-4o
MAX_CONCURRENT_AGENTS=4
```

Example for **Anthropic**:
```env
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-3-5-sonnet-20241022
MAX_CONCURRENT_AGENTS=4
```

Restart the backend (`docker compose restart backend` or restart `uvicorn`) so the new `.env` values load.

### Step 3: Launch an Agent on a Real Public GitHub Repository
1. Click **`New Task`** in the Control Plane.
2. Fill in:
   - **Task Title:** e.g., `Add edge-case handling to parse_config`
   - **Repository URL:** `https://github.com/<owner>/<repo>.git`
   - **Branch:** `main`
   - **Test Command:** e.g., `pytest -v` (or `npm test` for JS/TS repos)
   - **Agent Prompt:** Clear description of the bug/feature and expected behavior.
3. Click **`Launch Agent`**.

> **Private GitHub Repositories:** Pass a fine-grained Personal Access Token in the clone URL (`https://<TOKEN>@github.com/org/repo.git`) or configure a Git credential helper on the host/container. Never commit tokens to `.env.example` or git history.

> **API Rate Limits with 4–5 Concurrent Agents:** Free-tier LLM API keys sometimes cap requests-per-minute (RPM). If you hit `429 Too Many Requests` when running 5 agents simultaneously, lower `MAX_CONCURRENT_AGENTS=3` or `4` in `.env` or upgrade your API tier.

---

## 6. Running Automated Tests & Benchmarking Startup Time

### Run the Built-In End-to-End Test Suite
```bash
cd backend
python3 -m unittest discover -s tests -v
```
This spins up 5 concurrent agents end-to-end, verifies warm cache hits (`>= 4/5`), verifies all 5 startup times are `< 5000ms`, verifies all 5 unit test suites pass after patching, and asserts all SSE event types (`startup_metrics`, `reasoning`, `terminal`, `diff`) were emitted.

### Measure Cold vs. Warm Docker Startup Latency
1. Clear the cache: `rm -rf .harness_cache` (or `make clean`).
2. Launch 1 agent against a medium GitHub repo (e.g., `https://github.com/pallets/click.git`). Note the **Cold Startup** (`Cache: COLD MISS`).
3. Immediately launch 4 more agents against the same repo. Note the **Warm Startup** (`Cache: WARM HIT`)—you will see startup drop dramatically (typically **under 2 seconds**) thanks to the bare mirror + prebuilt image.
4. Screenshot the Control Plane Metrics Bar and Execution Trace tab—this makes an outstanding portfolio artifact!

---

## 7. Deploying to the Cloud & Scaling from 5 Agents to 100+ Agents

### Deploying Your 5-Agent Harness to the Cloud (10 Minutes)
To make this truly **cloud-native** and accessible via a public URL:
1. Provision a single Linux VM with Docker installed:
   - **AWS EC2:** `t3.xlarge` (4 vCPU, 16 GB RAM) — easily runs 5–8 concurrent agent containers.
   - **GCP Compute Engine:** `e2-standard-4` (4 vCPU, 16 GB RAM).
   - **Hetzner / DigitalOcean:** 4 vCPU / 8–16 GB RAM droplet (~$20–40/mo).
2. Copy the repo to the VM, set `.env`, and run `docker compose up -d --build`.
3. Put **Caddy** or **Nginx** in front with HTTPS (Let's Encrypt) and basic auth so only you can trigger LLM runs.

### How to Scale This Architecture from 5 Agents → 100+ Agents (Interview Blueprint)
Our codebase is intentionally structured with clean interfaces (`SandboxDriver`, `EventBus`, `OrchestratorManager`) so you know *exactly* what swaps out to reach 100+ concurrent agents:

| Component | Current (4–5 Agents, 1 Node) | Scaled (100+ Agents, Multi-Node Cloud) |
|---|---|---|
| **Task Queue & Orchestrator** | `asyncio.Semaphore` in FastAPI | **Redis + Celery / Temporal / BullMQ** distributing jobs across a fleet of worker nodes |
| **Sandbox Isolation** | Docker containers (`docker_driver.py`) | **Kubernetes Ephemeral Pods**, **Firecracker microVMs** (AWS/Fly Machines), **gVisor**, or **Modal / E2B** for stronger kernel-level multi-tenant isolation |
| **Repo & Dep Caching** | Local NVMe bare git mirrors (`repo_cache.py`) | **Shared Read-Only NVMe / EFS / S3-backed snapshot volumes** + pre-warmed container pools (warm standby replicas) |
| **Event Streaming** | In-memory `EventBus` + SQLite (`event_bus.py`) | **Redis Pub/Sub or NATS JetStream** + **PostgreSQL** so any API replica can stream SSE to any browser client |
| **Patch Delivery** | Unified `.patch` download | Automated **GitHub App** integration opening draft Pull Requests with CI status checks |

---

## 8. Troubleshooting Common Issues

| Symptom | Cause | Fix |
|---|---|---|
| `sandbox_driver` shows `"local"` even though `.env` says `docker` | Docker Desktop isn't running, or backend cannot reach `/var/run/docker.sock` | Start Docker Desktop, verify `docker info` works, then restart the backend |
| `Docker sandbox start failed (image=coding-harness-sandbox:latest)` | Prebuilt sandbox image hasn't been built yet | Run `docker build -t coding-harness-sandbox:latest ./sandbox` |
| Frontend shows `Backend connection error` | Backend isn't running on port `8000` or CORS mismatch | Check `http://localhost:8000/api/health` and verify `CORS_ORIGINS` in `.env` |
| `429 Too Many Requests` with real LLM | Free-tier API RPM limit hit by 5 simultaneous agents | Lower `MAX_CONCURRENT_AGENTS=2` or `3` in `.env` |
| Windows Docker volume mount error on `sample_repo` | Running from a non-WSL path with restricted Docker File Sharing | Move project inside WSL2 (`~/projects/`) or enable the drive in Docker Desktop → Settings → Resources → File Sharing |

---

## 9. Resume & Interview Talking Points (Tesla / Big-Tech Ready)

### Honest, High-Impact Resume Bullets (for Your 5-Agent Build)
- *Architected a cloud-native AI coding-agent harness orchestrating concurrent autonomous agents in hardened Docker sandboxes (`--network=none`, `--cap-drop=ALL`, CPU/memory/PID caps).*
- *Engineered an iterative self-healing execution loop spanning repository indexing, LLM-driven code generation, automated test verification, and unified Git patch delivery.*
- *Cut sandbox startup latency to under 5 seconds (avg <2s warm) using prebuilt multi-runtime container images and a bare-mirror Git repository cache.*
- *Built a React + TypeScript control plane streaming real-time execution traces, agent reasoning, terminal stdout/stderr, and syntax-highlighted diffs via Server-Sent Events (SSE).*

### Top 4 Interview Questions You Can Now Answer Confidently
1. **"How do you prevent an AI agent from escaping the sandbox or breaking the host?"**
   - Point to `docker_driver.py` (`--cap-drop=ALL`, `--security-opt no-new-privileges`, `--network=none`, `--cpus`, `--memory`, `--pids-limit`, non-root UID 1000) and `tools.py` (`_safe_path()` blocking `../` path traversal).
2. **"How did you get environment startup under 5 seconds?"**
   - Point to `sandbox/Dockerfile` (eliminating runtime `apt`/`pip` installs) and `repo_cache.py` (bare Git mirrors eliminating repeated HTTPS clones across concurrent agents).
3. **"Why SSE instead of WebSockets for the React control plane?"**
   - Telemetry is strictly unidirectional (server → browser), SSE runs over standard HTTP/2 with automatic browser reconnection (`EventSource`), plays nicely with load balancers/proxies, and stays simpler to scale than stateful bidirectional WebSockets.
4. **"What breaks first if you scale from 5 agents to 100+ agents?"**
   - Single-host CPU/RAM contention, Docker daemon socket throughput, SQLite write locking, and in-memory SSE fan-out—which you solve by moving to Kubernetes/Firecracker workers, PostgreSQL, and Redis Pub/Sub.
