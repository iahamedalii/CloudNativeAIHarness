# AWS EC2 Production Deployment Guide

This runbook deploys the full **Cloud-Native AI Coding Harness** (Nginx + React SPA + FastAPI + PostgreSQL 16 + Redis 7 + 2 Worker Replicas + Docker Sandboxes) onto a single **Ubuntu 24.04 EC2** instance.

---

## 1. Launch EC2 Instance (AWS Console)

- **AMI:** Ubuntu Server 24.04 LTS (64-bit x86)
- **Instance Type:** `m7i-flex.large` (2 vCPU, 8 GB RAM) — handles PostgreSQL, Redis, FastAPI, 2 workers, and 4–5 concurrent Docker sandboxes comfortably.
- **Storage:** `30 GiB gp3` root volume (room for Docker images, bare-mirror Git cache, and ephemeral workspaces).
- **Security Group Inbound Rules:**
  - `SSH (22)` → **My IP** (IPv4)
  - `HTTP (80)` → `0.0.0.0/0` (Nginx serves the UI and proxies `/api/*` + SSE internally; do **not** open ports `5173`, `8000`, `5432`, or `6379`)
- **Key Pair:** Create or select your `.pem` key pair and download it.

---

## 2. SSH & Bootstrap the Host

```bash
chmod 400 ~/.ssh/harness-ec2.pem
ssh -i ~/.ssh/harness-ec2.pem ubuntu@<EC2_PUBLIC_IP>
```

Clone your repository and run the one-command bootstrap script:

```bash
git clone https://github.com/iahamedalii/CloudNativeAIHarness.git
cd CloudNativeAIHarness
chmod +x deploy/ec2-setup.sh
./deploy/ec2-setup.sh
```

Apply the new `docker` group membership (or log out and SSH back in):

```bash
newgrp docker
```

---

## 3. Configure `.env`

```bash
nano .env
```

Set your LLM provider and host workspace path:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=your-gemini-key
GEMINI_MODEL=gemini-2.5-flash

# Optional: switch to Groq free tier (1,000 req/day, 30 RPM) for heavy parallel demos
# LLM_PROVIDER=groq
# GROQ_API_KEY=your-groq-key
# GROQ_MODEL=llama-3.3-70b-versatile

MAX_CONCURRENT_AGENTS=5
WORKER_CONCURRENCY=2
HOST_WORKSPACE_ROOT=/home/ubuntu/CloudNativeAIHarness/.harness_workspaces
```

---

## 4. Build & Launch Production Stack

```bash
cd ~/CloudNativeAIHarness
docker compose -f docker-compose.prod.yml up -d --build
```

Verify all services are healthy:

```bash
docker compose -f docker-compose.prod.yml ps
curl -s http://localhost/api/health
```

Open **`http://<EC2_PUBLIC_IP>`** in your browser. All REST calls, artifact downloads, and live SSE streams route cleanly through Nginx on port `80`.

---

## 5. Cost Discipline & Resuming a Stopped Instance

When you are done testing or recording your portfolio demo, **Stop** (do not terminate) the EC2 instance in the AWS Console so compute billing drops to `$0/hr` while keeping your Docker images and database intact.

When you start the instance again, AWS assigns a **new Public IPv4 address**. Because the frontend uses same-origin relative URLs behind Nginx on port `80`, **you do not need to update `.env` or rebuild any containers** — just run:

```bash
# On your local machine (WSL2 / terminal)
ssh -i ~/.ssh/harness-ec2.pem ubuntu@<NEW_PUBLIC_IP>

# Inside EC2
cd ~/CloudNativeAIHarness
docker compose -f docker-compose.prod.yml up -d
docker compose -f docker-compose.prod.yml ps
curl -s http://localhost/api/health
```

Then open **`http://<NEW_PUBLIC_IP>`** in your browser.

*(Optional: If you pushed new code to GitHub since the last stop, run `git pull && docker compose -f docker-compose.prod.yml up -d --build` inside `~/CloudNativeAIHarness`.)*
