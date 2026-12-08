# =============================================================================
# Prebuilt Sandbox Base Image (Target: <5s container startup)
# Pre-installs Python 3.11, Node.js 20, git, pytest, ruff, ripgrep, and a
# hardened non-root `agent` user so agents start immediately without installs.
# =============================================================================
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Install core dev/CLI tooling and Node.js 20 in a single layer
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    ca-certificates \
    ripgrep \
    patch \
    diffutils \
    build-essential \
    gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

# Pre-install common Python test & lint tools for zero-install cold starts
RUN pip install --no-cache-dir \
    pytest==8.3.3 \
    pytest-cov==5.0.0 \
    ruff==0.6.9 \
    mypy==1.11.2

# Create an unprivileged non-root user for sandbox isolation
RUN useradd -m -u 1000 -s /bin/bash agent \
    && mkdir -p /workspace /cache \
    && chown -R agent:agent /workspace /cache

USER agent
WORKDIR /workspace

# Keep container alive for fast `docker exec` tool calls
CMD ["sleep", "infinity"]
