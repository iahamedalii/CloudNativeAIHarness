#!/usr/bin/env bash
# =============================================================================
# One-Command Ubuntu 24.04 EC2 Bootstrap for Cloud-Native AI Coding Harness
# Recommended Instance: m7i-flex.large (2 vCPU, 8 GB RAM, 30 GB gp3)
# =============================================================================
set -euo pipefail

echo "==> [1/4] Installing Docker Engine & Docker Compose plugin..."
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl gnupg git
sudo install -m 0755 -d /etc/apt/keyrings
if [ ! -f /etc/apt/keyrings/docker.gpg ]; then
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  sudo chmod a+r /etc/apt/keyrings/docker.gpg
fi

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null

sudo apt-get update -y
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker "$USER"

echo "==> [2/4] Preparing workspace directory..."
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
mkdir -p "$REPO_DIR/.harness_workspaces"
chmod 777 "$REPO_DIR/.harness_workspaces"

echo "==> [3/4] Checking .env configuration..."
if [ ! -f "$REPO_DIR/.env" ]; then
  cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
  echo "HOST_WORKSPACE_ROOT=$REPO_DIR/.harness_workspaces" >> "$REPO_DIR/.env"
  echo "Created $REPO_DIR/.env — edit it to add your GEMINI_API_KEY or GROQ_API_KEY!"
else
  echo "Found existing $REPO_DIR/.env"
fi

echo "==> [4/4] Bootstrap complete!"
echo ""
echo "Next steps:"
echo "  1. Log out & SSH back in (or run: newgrp docker)"
echo "  2. Edit .env with your LLM provider key: nano $REPO_DIR/.env"
echo "  3. Launch production stack:"
echo "     cd $REPO_DIR && docker compose -f docker-compose.prod.yml up -d --build"
echo "  4. Verify health: curl http://localhost/api/health"
