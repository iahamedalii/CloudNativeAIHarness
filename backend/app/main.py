"""FastAPI entrypoint exposing REST control endpoints, approval gates, tool audits, and live SSE streams."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse

from app.config import settings
from app.db import Database
from app.models import (
    AgentRun,
    BatchCreateRequest,
    HarnessMetrics,
    RejectRequest,
    StreamEvent,
    TaskCreateRequest,
    ToolAuditRecord,
)
from app.orchestrator.manager import OrchestratorManager
from app.streaming.event_bus import EventBus

DEMO_FIVE_AGENT_TASKS: list[TaskCreateRequest] = [
    TaskCreateRequest(
        title="Fix compound_interest & safe_divide",
        repo_url="sample://local",
        prompt="Fix the compound interest formula and ZeroDivisionError handling in src/calculator.py so test_calculator.py passes.",
        test_command="python3 -m unittest tests/test_calculator.py -v",
    ),
    TaskCreateRequest(
        title="Fix sliding window rate limiter",
        repo_url="sample://local",
        prompt="Fix the off-by-one request limit and exact cutoff boundary eviction in src/rate_limiter.py so test_rate_limiter.py passes.",
        test_command="python3 -m unittest tests/test_rate_limiter.py -v",
    ),
    TaskCreateRequest(
        title="Fix LRU cache eviction order",
        repo_url="sample://local",
        prompt="Fix LRUCache.get recency update and LRUCache.put eviction order in src/cache.py so test_cache.py passes.",
        test_command="python3 -m unittest tests/test_cache.py -v",
    ),
    TaskCreateRequest(
        title="Fix CSV quoted-comma parser",
        repo_url="sample://local",
        prompt="Fix parse_csv_line in src/parser.py to properly parse double-quoted fields containing commas so test_parser.py passes.",
        test_command="python3 -m unittest tests/test_parser.py -v",
    ),
    TaskCreateRequest(
        title="Fix interval scheduler merging",
        repo_url="sample://local",
        prompt="Fix merge_intervals in src/scheduler.py to sort unsorted inputs and merge touching intervals so test_scheduler.py passes.",
        test_command="python3 -m unittest tests/test_scheduler.py -v",
    ),
]


def create_app() -> FastAPI:
    db = Database(settings.db_path)
    event_bus = EventBus(db)
    orchestrator = OrchestratorManager(settings, db, event_bus)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await orchestrator.initialize()
        yield

    app = FastAPI(
        title="Cloud-Native AI Coding Harness",
        version="2.0.0-phase1",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.db = db
    app.state.event_bus = event_bus
    app.state.orchestrator = orchestrator

    @app.get("/api/health")
    async def health() -> dict[str, str | int]:
        return {
            "status": "ok",
            "version": "phase-1",
            "sandbox_driver": orchestrator.active_driver_name,
            "llm_provider": settings.llm_provider,
            "max_concurrent_agents": settings.max_concurrent_agents,
        }

    @app.get("/api/metrics", response_model=HarnessMetrics)
    async def metrics() -> HarnessMetrics:
        return await orchestrator.get_metrics()

    @app.get("/api/runs", response_model=list[AgentRun])
    async def list_runs(limit: int = 100) -> list[AgentRun]:
        return await asyncio.to_thread(db.list_runs, limit)

    @app.post("/api/runs", response_model=AgentRun, status_code=201)
    async def create_run(req: TaskCreateRequest) -> AgentRun:
        return await orchestrator.submit_task(req)

    @app.post("/api/runs/batch", response_model=list[AgentRun], status_code=201)
    async def create_batch(req: BatchCreateRequest) -> list[AgentRun]:
        return await orchestrator.submit_batch(req.tasks)

    @app.post("/api/demo/launch-5-agents", response_model=list[AgentRun], status_code=201)
    async def launch_five_demo_agents() -> list[AgentRun]:
        return await orchestrator.submit_batch(DEMO_FIVE_AGENT_TASKS)

    @app.get("/api/runs/{run_id}", response_model=AgentRun)
    async def get_run(run_id: str) -> AgentRun:
        run = await asyncio.to_thread(db.get_run, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return run

    @app.get("/api/runs/{run_id}/events", response_model=list[StreamEvent])
    async def get_run_events(run_id: str) -> list[StreamEvent]:
        run = await asyncio.to_thread(db.get_run, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return await asyncio.to_thread(db.list_events, run_id)

    @app.get("/api/runs/{run_id}/tools", response_model=list[ToolAuditRecord])
    async def get_run_tools(run_id: str) -> list[ToolAuditRecord]:
        run = await asyncio.to_thread(db.get_run, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return await asyncio.to_thread(db.list_tool_audits, run_id)

    @app.post("/api/runs/{run_id}/approve", response_model=AgentRun)
    async def approve_run(run_id: str) -> AgentRun:
        run = await orchestrator.approve_run(run_id)
        if not run:
            raise HTTPException(status_code=400, detail="Run is not awaiting approval")
        return run

    @app.post("/api/runs/{run_id}/reject", response_model=AgentRun)
    async def reject_run(run_id: str, body: RejectRequest) -> AgentRun:
        run = await orchestrator.reject_run(run_id, body.reason)
        if not run:
            raise HTTPException(status_code=400, detail="Run is not awaiting approval")
        return run

    @app.get("/api/runs/{run_id}/patch", response_class=PlainTextResponse)
    async def download_patch(run_id: str) -> PlainTextResponse:
        run = await asyncio.to_thread(db.get_run, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return PlainTextResponse(
            content=run.patch_diff or "",
            headers={"Content-Disposition": f'attachment; filename="agent-{run.id}.patch"'},
        )

    @app.post("/api/runs/{run_id}/cancel")
    async def cancel_run(run_id: str) -> dict[str, bool]:
        cancelled = await orchestrator.cancel_run(run_id)
        return {"cancelled": cancelled}

    @app.get("/api/runs/{run_id}/stream")
    async def stream_run(run_id: str) -> StreamingResponse:
        run = await asyncio.to_thread(db.get_run, run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Run not found")
        return StreamingResponse(
            event_bus.subscribe(run_id=run_id, replay_history=True),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/stream")
    async def stream_all() -> StreamingResponse:
        return StreamingResponse(
            event_bus.subscribe(run_id=None, replay_history=False),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


app = create_app()
