# Cloud-Native AI Coding Harness

A distributed, multi-agent software engineering platform that executes autonomous coding tasks inside **air-gapped Docker sandboxes (`<1s` startup)** with **least-privilege RBAC tool enforcement**, **Planner Fan-Out parallelism**, **PostgreSQL + Redis distributed workers**, and a **real-time Server-Sent Events (SSE) control plane**.

> **Live Demo Video:** [Watch the full AWS EC2 end-to-end walkthrough (Google Drive)](https://drive.google.com/file/d/18GJgLCMfK00jtvBCGp3sGAUTxZuy6DRz/view?usp=sharing)

---

## Control Plane Preview

| Light Editorial Workbench (Planner Fan-Out) | Dark Studio Mode (Execution Trace / Diff) |
| :---: | :---: |
| ![Light Control Plane](docs/screenshots/dashboard-light.png) | ![Dark Control Plane](docs/screenshots/dashboard-dark.png) |

**Review Agent, RBAC Tool Audit & Gated Artifact Delivery:**

![Review and Audit Panel](docs/screenshots/review-audit.png)

---

## Verified Benchmarks (Local WSL2 & AWS EC2 `m7i-flex.large`)

| Metric | Observed Result | Engineering Mechanism |
| --- | --- | --- |
| **Sandbox Startup Time** | **0.28s – 0.66s** (`100% < 5s SLA`) | Prebuilt `coding-harness-sandbox:latest` image + bare-mirror Git cache |
| **Repository Cache Hit Rate** | **100%** on warm runs | Local bare-mirror `--reference` cloning in `RepoCacheManager` |
| **Parallel Fan-Out (2x–3x)** | **~5.0s** for parallel subtasks | Redis job queue + 2 stateless worker replicas executing sibling containers |
| **Sandbox Isolation** | Zero network (`--network none`), non-root `uid=1000`, CPU/RAM/PID caps | Docker-out-of-Docker (DooD) hardened ephemeral containers |

---

## System Architecture

```mermaid
flowchart TB
    User["Developer Browser (React + Tailwind Light/Dark UI)"] -->|"HTTP :80 / Unbuffered SSE"| Nginx["Nginx Reverse Proxy"]
    Nginx -->|"REST + SSE /api/*"| API["FastAPI Control Plane"]
    API -->|"Atomic Leases & Audit Logs"| PG["PostgreSQL 16"]
    API -->|"Job Queue (LPUSH/BRPOP) + Pub/Sub SSE"| Redis["Redis 7"]
    Redis -->|"Claim Tasks"| W1["Worker Replica 1"]
    Redis -->|"Claim Tasks"| W2["Worker Replica 2"]
    W1 -->|"4-Role Pipeline + RBAC ToolRegistry"| S1["Docker Sandbox (Air-Gapped)"]
    W2 -->|"4-Role Pipeline + RBAC ToolRegistry"| S2["Docker Sandbox (Air-Gapped)"]
    W1 -.->|"Structured JSON / Tool Calls"| LLM["LLM Provider (Gemini / Groq / OpenAI / Anthropic / Ollama)"]
    W2 -.->|"Structured JSON / Tool Calls"| LLM
```

---

## 4-Role Agent Pipeline & Least-Privilege RBAC

Every agent run progresses through four specialized logical roles governed by a centralized `ToolRegistry` that records every tool call to `tool_audits` and blocks unauthorized actions:

| Agent Role | Permissions | Responsibility |
| --- | --- | --- |
| **1. Repository Analyst** | Read-only (`list_files`, `read_file`) | Indexes file tree, detects languages, selects relevant files, and auto-detects test commands (`pytest`, `unittest`, `npm test`, `Makefile`, or polyglot `&&` chains). |
| **2. Coding Agent** | Read + Write (`read_file`, `write_file`, `git_diff`) | Generates minimal surgical edits via structured JSON schema and self-heals on test failures (bounded iterations). |
| **3. Testing Agent** | Execution (`run_command`) | Runs baseline bug reproduction and post-patch verification inside the air-gapped Docker sandbox. |
| **4. Review Agent** | Read-only (`git_diff`, `read_file`) | Independently audits the unified diff, security posture, and test evidence before pausing at the **Human Approval Gate**. |

### Key Capabilities
- **Planner Fan-Out (Multi-Agent Split):** Decomposes a multi-module task into 2–3 non-overlapping subtasks, executes them concurrently across workers, merges all child `.patch` diffs into the parent workspace, and runs unified integration tests + Review Agent + Approval.
- **5-Provider LLM Abstraction (+ Demo Mode):** Switch seamlessly via `.env` between **Gemini**, **Groq**, **OpenAI**, **Anthropic**, local **Ollama** (e.g., `qwen3:8b` for zero-cost unlimited local testing with automatic `<think>` tag stripping), or deterministic `demo` mode.
- **Safe ZIP Upload & Artifact Delivery:** Validates uploaded `.zip` archives against path traversal (`../`), symlinks, and zip bombs (25 MB cap). Unlocks downloadable `implementation.patch`, `modified-project.zip`, and `execution-report.json` strictly after Human Approval.
- **Distributed Lease & Crash Recovery:** Workers claim queued jobs via atomic PostgreSQL `UPDATE ... RETURNING *` leases with Redis heartbeats; expired leases are automatically requeued if a worker crashes mid-run.
- **Live Editorial Workbench UI:** Light/Dark studio theme, connected horizontal 4-role stepper, vertical Execution Timeline, live streaming Terminal, unified Diff viewer, and Review & RBAC Audit tab.

---

## Live Demo & Benchmark Repositories

Each public repository below contains intentionally seeded defects and zero runtime dependencies so it can be cloned and verified directly inside the air-gapped Docker sandboxes with **Test Command left blank (auto-detected)**:

| Repository | Stack | Auto-Detected Test Command | Recommended Mode | What It Demonstrates |
| --- | --- | --- | --- | --- |
| [**`demo-order-service`**](https://github.com/iahamedalii/demo-order-service) | Python 3.11 (`pytest`) | `pytest -q` | **3x Planner Fan-Out** | 3-module microservice (`pricing.py`, `inventory.py`, `webhooks.py`) split across parallel workers & merged |
| [**`demo-node-toolkit`**](https://github.com/iahamedalii/demo-node-toolkit) | Node.js 20 (`node --test`) | `npm test` | **2x Planner Fan-Out** | Zero-dependency JavaScript execution & multi-language auto-detection |
| [**`demo-fintech-ledger`**](https://github.com/iahamedalii/demo-fintech-ledger) | Polyglot Python 3.11 + Node.js 20 | `pytest -q && npm test` | **3x Planner Fan-Out** | End-to-end double-entry ledger, bank reconciliation & Node CSV exporter verified in one chained run |

---

## Quick Start (Local Development — Zero Cloud Cost)

You can run the full distributed stack locally anytime without turning on AWS EC2.

### 1. Configure Environment
```bash
cp .env.example .env
```

Choose your LLM provider in `.env`:
- **Local Ollama (Zero API keys, unlimited free testing):**
  ```env
  LLM_PROVIDER=ollama
  OLLAMA_BASE_URL=http://host.docker.internal:11434/v1
  OLLAMA_MODEL=qwen3:8b
  ```
  *(Make sure Ollama is running on your host and listening on `0.0.0.0:11434` so Docker containers can reach it.)*
- **Cloud APIs:** Set `LLM_PROVIDER=gemini` (with `GEMINI_API_KEY`), `LLM_PROVIDER=groq` (with `GROQ_API_KEY`), `openai`, `anthropic`, or `demo`.

### 2. Launch the Local Distributed Stack
```bash
docker compose up -d --build
```
- **Control Plane UI:** `http://localhost:5173`
- **FastAPI Backend & Docs:** `http://localhost:8000/docs`
- **Health Check:** `http://localhost:8000/api/health`

### 3. Run Automated Tests
```bash
PYTHONPATH=backend python3 -m unittest discover -s backend/tests -p "test_*.py" -v
```

---

## Production & AWS EC2 Deployment

Production mode compiles the React frontend into a static bundle served by **Nginx on port 80**, with unbuffered SSE proxying (`proxy_buffering off`, `X-Accel-Buffering: no`) and internal-only PostgreSQL, Redis, and FastAPI services:

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

### Resuming a Stopped EC2 Instance (New Public IPv4)

Because Nginx routes both the UI and `/api/*` on the same origin (port `80`), **no `.env` or code changes are needed** when AWS assigns a new Public IPv4 after stopping and starting the instance. Simply SSH in with the new IP and verify the stack:

```bash
# 1. SSH into EC2 using the new Public IPv4 from the AWS Console
ssh -i ~/.ssh/harness-ec2.pem ubuntu@<NEW_PUBLIC_IP>

# 2. Ensure all production containers are running and healthy
cd ~/CloudNativeAIHarness
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps
curl -s http://localhost/api/health
```

Then open **`http://<NEW_PUBLIC_IP>`** in your browser.

For full first-time AWS EC2 deployment instructions (Ubuntu 24.04 on `m7i-flex.large` with `deploy/ec2-setup.sh`), see **[`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md)**.

---

## Project Structure

```text
├── backend/
│   ├── app/
│   │   ├── agent/          # 4-role agents, Planner Fan-Out, RBAC ToolRegistry, 5-provider LLM client
│   │   ├── cache/          # Bare-mirror Git cache + safe ZIP ingestion
│   │   ├── orchestrator/   # Run lifecycle, lease recovery, metrics
│   │   ├── sandbox/        # Docker DooD & local sandbox drivers
│   │   ├── streaming/      # Redis Pub/Sub + SSE event bus
│   │   ├── db.py           # PostgreSQL 16 (SQLAlchemy 2.0) + SQLite fallback
│   │   ├── queue.py        # Redis job queue + worker heartbeats
│   │   ├── worker.py       # Stateless horizontally scalable worker process
│   │   └── main.py         # FastAPI REST & SSE endpoints
│   └── tests/              # End-to-end, Ollama provider & distributed lease unit tests
├── frontend/               # React + TypeScript + Tailwind (Light/Dark editorial UI)
├── nginx/                  # Production reverse proxy config (unbuffered SSE)
├── sandbox/                # Prebuilt Python 3.11 + Node 20 non-root sandbox image
├── deploy/                 # Ubuntu 24.04 EC2 bootstrap script
├── docs/                   # AWS EC2 deployment runbook & UI screenshots
├── docker-compose.yml      # Local development stack (with Ollama host-gateway)
└── docker-compose.prod.yml # Production single-port Nginx stack
```
