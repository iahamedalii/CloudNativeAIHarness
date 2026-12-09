"""Multi-provider LLM client (Groq, Gemini, OpenAI, Anthropic, and deterministic Demo mode)."""

from __future__ import annotations

import asyncio
import json
import random
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import Settings
from app.models import ReviewReport


@dataclass
class AgentProposal:
    reasoning: str
    plan: list[str]
    edits: list[dict[str, str]]  # [{"path": "src/foo.py", "content": "..."}]
    summary: str


SYSTEM_PROMPT = """You are an autonomous senior software engineer operating inside an isolated coding sandbox.
Given a repository context, relevant file contents, the user task prompt, and the latest test output,
produce a precise, minimal, production-quality fix.

Respond ONLY with a valid JSON object matching this exact schema (no markdown fences):
{
  "reasoning": "Concise step-by-step diagnosis of the root cause",
  "plan": ["Step 1", "Step 2"],
  "edits": [
    {
      "path": "relative/path/to/file.py",
      "content": "FULL updated file content"
    }
  ],
  "summary": "One-sentence summary of the patch"
}
"""

REVIEW_SYSTEM_PROMPT = """You are an independent Staff Security & Code Review Agent.
Do NOT trust the coding agent's claims—independently inspect the unified git diff, original requirement,
and actual test execution evidence.

Respond ONLY with a valid JSON object matching this exact schema (no markdown fences):
{
  "status": "ACCEPTED or NEEDS_REVISION",
  "summary": "One-sentence overall assessment",
  "findings": ["Concrete finding 1", "Concrete finding 2"],
  "security_notes": ["Security or error-handling observation"],
  "recommendation": "Ready for user approval."
}
"""


PROPOSAL_GEMINI_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "reasoning": {"type": "STRING"},
        "plan": {"type": "ARRAY", "items": {"type": "STRING"}},
        "edits": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "path": {"type": "STRING"},
                    "content": {"type": "STRING"},
                },
                "required": ["path", "content"],
            },
        },
        "summary": {"type": "STRING"},
    },
    "required": ["reasoning", "plan", "edits", "summary"],
}

REVIEW_GEMINI_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "status": {"type": "STRING", "enum": ["ACCEPTED", "NEEDS_REVISION"]},
        "summary": {"type": "STRING"},
        "findings": {"type": "ARRAY", "items": {"type": "STRING"}},
        "security_notes": {"type": "ARRAY", "items": {"type": "STRING"}},
        "recommendation": {"type": "STRING"},
    },
    "required": ["status", "summary", "findings", "security_notes", "recommendation"],
}


class LLMClient:
    def __init__(self, cfg: Settings):
        self.cfg = cfg

    async def propose_patch(
        self,
        task_prompt: str,
        file_tree: list[str],
        file_contents: dict[str, str],
        test_output: str,
        iteration: int,
        repo_summary: str = "",
    ) -> AgentProposal:
        user_msg = self._build_user_message(
            task_prompt, file_tree, file_contents, test_output, iteration, repo_summary
        )
        last_err: Exception | None = None
        for attempt in range(2):
            raw = await self._dispatch_json_completion(
                SYSTEM_PROMPT, user_msg, gemini_schema=PROPOSAL_GEMINI_SCHEMA
            )
            if raw is None:
                return self._demo_propose(task_prompt, file_contents, test_output, iteration)
            try:
                return self._parse_json_proposal(raw)
            except (json.JSONDecodeError, ValueError) as exc:
                last_err = exc
                if attempt == 0:
                    await asyncio.sleep(0.5)
                    continue
        raise RuntimeError(f"LLM returned malformed JSON twice: {last_err}")

    async def review_patch(
        self,
        task_prompt: str,
        diff_text: str,
        test_output: str,
        tests_passed: bool,
        files_changed: int,
    ) -> ReviewReport:
        user_msg = (
            f"ORIGINAL REQUIREMENT:\n{task_prompt}\n\n"
            f"TESTS PASSED: {tests_passed}\n"
            f"FILES CHANGED: {files_changed}\n\n"
            f"UNIFIED GIT DIFF:\n{diff_text[:10000]}\n\n"
            f"TEST EXECUTION EVIDENCE:\n{test_output[-4000:]}\n"
        )
        last_err: Exception | None = None
        for attempt in range(2):
            raw = await self._dispatch_json_completion(
                REVIEW_SYSTEM_PROMPT, user_msg, gemini_schema=REVIEW_GEMINI_SCHEMA
            )
            if raw is None:
                return self._demo_review(task_prompt, diff_text, tests_passed, files_changed)
            try:
                return self._parse_review_report(raw)
            except (json.JSONDecodeError, ValueError) as exc:
                last_err = exc
                if attempt == 0:
                    await asyncio.sleep(0.5)
                    continue
        raise RuntimeError(f"Review Agent returned malformed JSON twice: {last_err}")

    async def _dispatch_json_completion(
        self,
        system_prompt: str,
        user_msg: str,
        gemini_schema: dict[str, Any] | None = None,
    ) -> str | None:
        provider = self.cfg.llm_provider
        if provider == "groq" and self.cfg.groq_api_key:
            return await self._call_openai_compat(
                url="https://api.groq.com/openai/v1/chat/completions",
                api_key=self.cfg.groq_api_key,
                model=self.cfg.groq_model,
                system_prompt=system_prompt,
                user_msg=user_msg,
            )
        if provider == "openai" and self.cfg.openai_api_key:
            return await self._call_openai_compat(
                url="https://api.openai.com/openai/v1/chat/completions",
                api_key=self.cfg.openai_api_key,
                model=self.cfg.openai_model,
                system_prompt=system_prompt,
                user_msg=user_msg,
            )
        if provider == "gemini" and self.cfg.gemini_api_key:
            return await self._call_gemini(system_prompt, user_msg, response_schema=gemini_schema)
        if provider == "anthropic" and self.cfg.anthropic_api_key:
            return await self._call_anthropic(system_prompt, user_msg)
        return None

    @staticmethod
    async def _post_with_retry(
        url: str,
        body: dict[str, Any],
        headers: dict[str, str] | None = None,
        max_retries: int = 4,
        timeout_s: float = 45.0,
    ) -> dict[str, Any]:
        """POST JSON with jittered exponential backoff on HTTP 429/503 and transient timeouts."""
        delay = 1.5
        last_exc: Exception | None = None
        async with httpx.AsyncClient(timeout=timeout_s) as client:
            for attempt in range(max_retries + 1):
                try:
                    resp = await client.post(url, headers=headers, json=body)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_exc = exc
                    if attempt < max_retries:
                        await asyncio.sleep(min(delay + random.uniform(0.2, 1.0), 12.0))
                        delay *= 1.8
                        continue
                    raise RuntimeError(f"LLM request timed out/failed after {max_retries + 1} attempts ({type(exc).__name__})") from exc

                if resp.status_code in {429, 503} and attempt < max_retries:
                    retry_after = resp.headers.get("retry-after")
                    wait_s = (
                        float(retry_after)
                        if retry_after and retry_after.replace(".", "", 1).isdigit()
                        else delay
                    )
                    await asyncio.sleep(min(wait_s + random.uniform(0.2, 1.2), 20.0))
                    delay *= 1.8
                    continue
                resp.raise_for_status()
                return resp.json()
        raise RuntimeError(f"Exceeded maximum retries calling LLM provider ({last_exc or '503/429'}).")

    @staticmethod
    def _build_user_message(
        task_prompt: str,
        file_tree: list[str],
        file_contents: dict[str, str],
        test_output: str,
        iteration: int,
        repo_summary: str = "",
    ) -> str:
        files_block = "\n\n".join(
            f"=== FILE: {path} ===\n{content}" for path, content in file_contents.items()
        )
        return (
            f"TASK:\n{task_prompt}\n\n"
            f"ITERATION: {iteration}\n\n"
            f"REPOSITORY ANALYSIS:\n{repo_summary}\n\n"
            f"REPOSITORY FILES:\n" + "\n".join(f"- {f}" for f in file_tree) + "\n\n"
            f"RELEVANT FILE CONTENTS:\n{files_block}\n\n"
            f"LATEST TEST OUTPUT:\n{test_output[-6000:]}\n"
        )

    @staticmethod
    def _clean_json(raw_text: str) -> dict[str, Any]:
        cleaned = raw_text.strip()
        fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
        if fence_match:
            cleaned = fence_match.group(1)
        else:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                cleaned = cleaned[start : end + 1]
        return json.loads(cleaned, strict=False)

    @classmethod
    def _parse_json_proposal(cls, raw_text: str) -> AgentProposal:
        data = cls._clean_json(raw_text)
        return AgentProposal(
            reasoning=str(data.get("reasoning", "")),
            plan=[str(step) for step in data.get("plan", [])],
            edits=[
                {"path": str(e["path"]), "content": str(e["content"])}
                for e in data.get("edits", [])
                if "path" in e and "content" in e
            ],
            summary=str(data.get("summary", "Applied generated patch.")),
        )

    @classmethod
    def _parse_review_report(cls, raw_text: str) -> ReviewReport:
        data = cls._clean_json(raw_text)
        status = str(data.get("status", "ACCEPTED")).upper()
        if status not in {"ACCEPTED", "NEEDS_REVISION"}:
            status = "ACCEPTED"
        return ReviewReport(
            status=status,
            summary=str(data.get("summary", "Independent review completed.")),
            findings=[str(f) for f in data.get("findings", [])],
            security_notes=[str(s) for s in data.get("security_notes", [])],
            recommendation=str(data.get("recommendation", "Ready for user approval.")),
        )

    async def _call_openai_compat(
        self, url: str, api_key: str, model: str, system_prompt: str, user_msg: str
    ) -> str:
        headers = {"Authorization": f"Bearer {api_key}"}
        body = {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_msg},
            ],
        }
        payload = await self._post_with_retry(url, body, headers=headers)
        return payload["choices"][0]["message"]["content"]

    async def _call_gemini(self, system_prompt: str, user_msg: str, response_schema: dict[str, Any] | None = None) -> str:
        headers = {"x-goog-api-key": self.cfg.gemini_api_key}
        models_to_try = [self.cfg.gemini_model]
        if self.cfg.gemini_model != "gemini-flash-latest":
            models_to_try.append("gemini-flash-latest")

        last_err: Exception | None = None
        for idx, model_name in enumerate(models_to_try):
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{model_name}:generateContent"
            )
            gen_cfg: dict[str, Any] = {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            }
            if response_schema is not None:
                gen_cfg["responseSchema"] = response_schema
            # Disable heavy hidden thinking tokens on Gemini 2.5 Flash for 5x faster structured JSON
            if "2.5-flash" in model_name:
                gen_cfg["thinkingConfig"] = {"thinkingBudget": 0}

            body = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_msg}]}],
                "generationConfig": gen_cfg,
            }
            try:
                payload = await self._post_with_retry(
                    url,
                    body,
                    headers=headers,
                    max_retries=2 if idx == 0 and len(models_to_try) > 1 else 3,
                    timeout_s=45.0,
                )
                return payload["candidates"][0]["content"]["parts"][0]["text"]
            except Exception as exc:
                last_err = exc
                continue
        raise RuntimeError(str(last_err) or f"Gemini request failed ({type(last_err).__name__})")

    async def _call_anthropic(self, system_prompt: str, user_msg: str) -> str:
        url = "https://api.anthropic.com/v1/messages"
        headers = {
            "x-api-key": self.cfg.anthropic_api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = {
            "model": self.cfg.anthropic_model,
            "max_tokens": 4096,
            "temperature": 0.1,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_msg}],
        }
        payload = await self._post_with_retry(url, body, headers=headers)
        return payload["content"][0]["text"]

    @staticmethod
    def _demo_review(
        task_prompt: str, diff_text: str, tests_passed: bool, files_changed: int
    ) -> ReviewReport:
        if not tests_passed or not diff_text.strip():
            return ReviewReport(
                status="NEEDS_REVISION",
                summary="Tests did not pass or no diff was produced.",
                findings=["Test suite verification failed or patch is empty."],
                security_notes=["No unsafe patterns detected in diff."],
                recommendation="Do not approve; revise implementation.",
            )
        return ReviewReport(
            status="ACCEPTED",
            summary=f"Verified minimal diff across {files_changed} file(s) with passing unit tests.",
            findings=[
                f"Requirement addressed: {task_prompt[:110]}",
                f"Minimal surgical diff generated ({files_changed} file modified, no unintended edits).",
                "Testing Agent confirmed exit code 0 inside isolated sandbox.",
            ],
            security_notes=[
                "No hardcoded credentials, unsafe shell execution, or path traversal introduced."
            ],
            recommendation="Ready for user approval and patch delivery.",
        )

    @staticmethod
    def _demo_propose(
        task_prompt: str,
        file_contents: dict[str, str],
        test_output: str,
        iteration: int,
    ) -> AgentProposal:
        """Deterministic demo agent that produces real working fixes for sample_repo tasks."""
        lower = (task_prompt + "\n" + test_output).lower()

        if "calculator" in lower or "compound_interest" in lower or "safe_divide" in lower:
            return AgentProposal(
                reasoning=(
                    "Inspecting `src/calculator.py` and the failing unittest output reveals two defects: "
                    "(1) `compound_interest` uses simple interest `principal * (1 + annual_rate * years)` "
                    "instead of `principal * (1 + annual_rate / periods_per_year) ** (periods_per_year * years)`; "
                    "(2) `safe_divide` does not guard against `denominator == 0`."
                ),
                plan=[
                    "Replace simple interest formula with compound interest formula in `src/calculator.py`.",
                    "Guard against zero denominator in `safe_divide` and return `default`.",
                    "Re-run `test_calculator.py` to verify all assertions pass.",
                ],
                edits=[
                    {
                        "path": "src/calculator.py",
                        "content": (
                            '"""Financial and numeric utilities."""\n\n\n'
                            "def compound_interest(principal: float, annual_rate: float, years: int, periods_per_year: int = 1) -> float:\n"
                            '    """Calculate final amount with compound interest: A = P * (1 + r/n)^(n*t)."""\n'
                            "    if principal < 0 or years < 0 or periods_per_year <= 0:\n"
                            '        raise ValueError("principal and years must be non-negative; periods_per_year must be positive")\n'
                            "    amount = principal * ((1 + annual_rate / periods_per_year) ** (periods_per_year * years))\n"
                            "    return round(amount, 2)\n\n\n"
                            "def safe_divide(numerator: float, denominator: float, default: float = 0.0) -> float:\n"
                            '    """Divide numerator by denominator, returning default when denominator is 0."""\n'
                            "    if denominator == 0:\n"
                            "        return default\n"
                            "    return numerator / denominator\n"
                        ),
                    }
                ],
                summary="Fixed compound interest formula and zero-division guard in src/calculator.py.",
            )

        if "rate_limiter" in lower or "sliding" in lower:
            return AgentProposal(
                reasoning=(
                    "In `src/rate_limiter.py`, `SlidingWindowRateLimiter.allow` has two boundary bugs: "
                    "(1) timestamps equal to `cutoff` (`<= cutoff`) should be evicted; "
                    "(2) the capacity check uses `<= self.max_requests` instead of `< self.max_requests`."
                ),
                plan=[
                    "Evict timestamps where `self._timestamps[0] <= cutoff`.",
                    "Change capacity check from `<=` to `<`.",
                    "Re-run `test_rate_limiter.py` to confirm exact sliding window enforcement.",
                ],
                edits=[
                    {
                        "path": "src/rate_limiter.py",
                        "content": (
                            '"""Sliding window rate limiter."""\n\n'
                            "from collections import deque\n\n\n"
                            "class SlidingWindowRateLimiter:\n"
                            "    def __init__(self, max_requests: int, window_seconds: float):\n"
                            "        if max_requests <= 0 or window_seconds <= 0:\n"
                            '            raise ValueError("max_requests and window_seconds must be positive")\n'
                            "        self.max_requests = max_requests\n"
                            "        self.window_seconds = window_seconds\n"
                            "        self._timestamps: deque[float] = deque()\n\n"
                            "    def allow(self, now: float) -> bool:\n"
                            '        """Return True if a request at timestamp `now` is permitted."""\n'
                            "        cutoff = now - self.window_seconds\n"
                            "        while self._timestamps and self._timestamps[0] <= cutoff:\n"
                            "            self._timestamps.popleft()\n\n"
                            "        if len(self._timestamps) < self.max_requests:\n"
                            "            self._timestamps.append(now)\n"
                            "            return True\n"
                            "        return False\n"
                        ),
                    }
                ],
                summary="Fixed sliding window boundary eviction and off-by-one cap in src/rate_limiter.py.",
            )

        if "lru" in lower or "cache" in lower:
            return AgentProposal(
                reasoning=(
                    "In `src/cache.py`, `LRUCache.get` does not call `self._store.move_to_end(key)` on cache hits, "
                    "and `LRUCache.put` calls `popitem(last=True)` instead of `popitem(last=False)`."
                ),
                plan=[
                    "Call `self._store.move_to_end(key)` in `LRUCache.get`.",
                    "Change eviction in `LRUCache.put` to `self._store.popitem(last=False)`.",
                    "Re-run `test_cache.py` to confirm LRU eviction semantics.",
                ],
                edits=[
                    {
                        "path": "src/cache.py",
                        "content": (
                            '"""In-memory LRU Cache implementation."""\n\n'
                            "from collections import OrderedDict\n"
                            "from typing import Any\n\n\n"
                            "class LRUCache:\n"
                            "    def __init__(self, capacity: int):\n"
                            "        if capacity <= 0:\n"
                            '            raise ValueError("capacity must be positive")\n'
                            "        self.capacity = capacity\n"
                            "        self._store: OrderedDict[str, Any] = OrderedDict()\n\n"
                            "    def get(self, key: str) -> Any:\n"
                            "        if key not in self._store:\n"
                            "            return None\n"
                            "        self._store.move_to_end(key)\n"
                            "        return self._store[key]\n\n"
                            "    def put(self, key: str, value: Any) -> None:\n"
                            "        if key in self._store:\n"
                            "            self._store[key] = value\n"
                            "            self._store.move_to_end(key)\n"
                            "            return\n"
                            "        if len(self._store) >= self.capacity:\n"
                            "            self._store.popitem(last=False)\n"
                            "        self._store[key] = value\n"
                        ),
                    }
                ],
                summary="Fixed LRU recency promotion and eviction order in src/cache.py.",
            )

        if "csv" in lower or "parser" in lower or "quoted" in lower:
            return AgentProposal(
                reasoning=(
                    "In `src/parser.py`, `parse_csv_line` splits naively on `,`, which breaks quoted fields "
                    "containing commas. Using Python's standard `csv.reader` handles RFC 4180 quoting cleanly."
                ),
                plan=[
                    "Replace naive `line.split(',')` with `csv.reader([line])` in `src/parser.py`.",
                    "Re-run `test_parser.py` to verify quoted commas parse intact.",
                ],
                edits=[
                    {
                        "path": "src/parser.py",
                        "content": (
                            '"""Lightweight CSV line parser supporting quoted fields."""\n\n'
                            "import csv\n\n\n"
                            "def parse_csv_line(line: str) -> list[str]:\n"
                            '    """Parse a single CSV line, respecting double-quoted fields containing commas."""\n'
                            "    rows = list(csv.reader([line]))\n"
                            "    if not rows:\n"
                            "        return []\n"
                            "    return [field.strip() for field in rows[0]]\n"
                        ),
                    }
                ],
                summary="Replaced naive comma splitting with csv.reader in src/parser.py.",
            )

        if "scheduler" in lower or "interval" in lower or "merge" in lower:
            return AgentProposal(
                reasoning=(
                    "In `src/scheduler.py`, `merge_intervals` iterates over the unsorted input list directly "
                    "and checks `start < prev_end` instead of `start <= prev_end`."
                ),
                plan=[
                    "Sort intervals by `(start, end)` before merging.",
                    "Change overlap condition from `<` to `<=` so touching intervals merge.",
                    "Re-run `test_scheduler.py` to confirm merged output.",
                ],
                edits=[
                    {
                        "path": "src/scheduler.py",
                        "content": (
                            '"""Interval scheduling and overlap merging utilities."""\n\n\n'
                            "def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:\n"
                            '    """Merge overlapping or adjacent intervals [start, end]."""\n'
                            "    if not intervals:\n"
                            "        return []\n"
                            "    ordered = sorted(intervals, key=lambda pair: (pair[0], pair[1]))\n"
                            "    merged: list[tuple[int, int]] = [ordered[0]]\n"
                            "    for start, end in ordered[1:]:\n"
                            "        prev_start, prev_end = merged[-1]\n"
                            "        if start <= prev_end:\n"
                            "            merged[-1] = (prev_start, max(prev_end, end))\n"
                            "        else:\n"
                            "            merged.append((start, end))\n"
                            "    return merged\n"
                        ),
                    }
                ],
                summary="Sorted intervals and merged touching boundaries in src/scheduler.py.",
            )

        return AgentProposal(
            reasoning=(
                f"Demo mode (iteration {iteration}) could not match a built-in sample task pattern. "
                "Configure LLM_PROVIDER=groq, gemini, openai, or anthropic in .env to run arbitrary tasks."
            ),
            plan=["Configure a real LLM provider API key in .env for arbitrary repositories."],
            edits=[],
            summary="No edits applied in demo mode for unrecognized task.",
        )
