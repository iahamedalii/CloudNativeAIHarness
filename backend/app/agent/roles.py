"""Four specialized logical agent roles interacting through the permissioned ToolRegistry.

1. RepositoryAnalystAgent (read-only): builds task-oriented repository context.
2. CodingAgent            (read + write): plans and applies minimal surgical edits.
3. TestingAgent           (execution): runs tests in isolated sandbox, returns verified evidence.
4. ReviewAgent            (read-only): independently reviews git diff and test evidence.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.agent.llm import AgentProposal, LLMClient
from app.agent.tools import ToolRegistry
from app.models import AgentRole, ReviewReport
from app.sandbox.base import CommandResult, OutputCallback


@dataclass
class RepositoryContext:
    file_tree: list[str]
    languages: list[str]
    config_files: list[str]
    relevant_files: list[str]
    file_contents: dict[str, str]
    summary: str


class RepositoryAnalystAgent:
    role = AgentRole.REPOSITORY_ANALYST

    async def analyze(self, tools: ToolRegistry, task_prompt: str, max_files: int = 8) -> RepositoryContext:
        file_tree = await tools.list_files(self.role)
        languages = self._detect_languages(file_tree)
        config_files = [
            f
            for f in file_tree
            if f.endswith(("requirements.txt", "pyproject.toml", "package.json", "Dockerfile", "Makefile"))
        ]
        relevant_files = self._select_relevant_files(file_tree, task_prompt, limit=max_files)
        file_contents: dict[str, str] = {}
        for path in relevant_files:
            file_contents[path] = await tools.read_file(self.role, path)

        summary = (
            f"Languages: {', '.join(languages) or 'unknown'} | "
            f"Total files: {len(file_tree)} | "
            f"Config files: {config_files or ['none']} | "
            f"Selected {len(relevant_files)} task-relevant files: {relevant_files}"
        )
        return RepositoryContext(
            file_tree=file_tree,
            languages=languages,
            config_files=config_files,
            relevant_files=relevant_files,
            file_contents=file_contents,
            summary=summary,
        )

    @staticmethod
    def detect_test_command(
        file_tree: list[str],
        package_json_text: str | None = None,
        makefile_text: str | None = None,
    ) -> str:
        """Auto-detect one or more test commands (chained with && for polyglot repos)."""
        commands: list[str] = []
        lower_files = {f.lower() for f in file_tree}

        has_py = any(f.endswith(".py") for f in file_tree)
        has_py_tests = any(
            (
                f.startswith("tests/")
                or "/tests/" in f
                or f.rsplit("/", 1)[-1].startswith("test_")
                or f.endswith("_test.py")
            )
            and f.endswith(".py")
            for f in file_tree
        )
        if has_py_tests:
            uses_pytest = any(
                name in lower_files for name in ("pytest.ini", "pyproject.toml", "conftest.py")
            )
            if uses_pytest:
                commands.append("pytest -q")
            elif any(f.startswith("tests/") and f.endswith(".py") for f in file_tree):
                commands.append("python3 -m unittest discover -s tests -v")
            else:
                commands.append("python3 -m unittest discover -v")

        if "package.json" in lower_files and package_json_text:
            try:
                import json as _json
                pkg = _json.loads(package_json_text)
                test_script = str((pkg.get("scripts") or {}).get("test", "")).strip()
                if test_script and "no test specified" not in test_script.lower():
                    commands.append("npm test")
            except Exception:
                pass

        if not commands and "makefile" in lower_files and makefile_text:
            if any(line.startswith("test:") for line in makefile_text.splitlines()):
                commands.append("make test")

        if commands:
            return " && ".join(commands)
        if has_py:
            return "python3 -m compileall -q ."
        return "echo 'No automated test suite detected; syntax check skipped'"

    @staticmethod
    def _detect_languages(file_tree: list[str]) -> list[str]:
        ext_map = {
            ".py": "Python",
            ".ts": "TypeScript",
            ".tsx": "TypeScript",
            ".js": "JavaScript",
            ".go": "Go",
            ".rs": "Rust",
            ".java": "Java",
        }
        found: set[str] = set()
        for f in file_tree:
            for ext, lang in ext_map.items():
                if f.endswith(ext):
                    found.add(lang)
        return sorted(found)

    @staticmethod
    def _select_relevant_files(file_tree: list[str], prompt: str, limit: int = 8) -> list[str]:
        prompt_tokens = {tok.strip(".,:;()[]\"'").lower() for tok in prompt.split() if len(tok) > 2}
        scored: list[tuple[int, str]] = []
        for path in file_tree:
            lower_path = path.lower()
            score = sum(3 for tok in prompt_tokens if tok in lower_path)
            if lower_path.endswith((".py", ".ts", ".tsx", ".js", ".go", ".rs")):
                score += 1
            scored.append((score, path))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return [p for _, p in scored[:limit]]


class CodingAgent:
    role = AgentRole.CODING_AGENT

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def plan_and_implement(
        self,
        tools: ToolRegistry,
        task_prompt: str,
        repo_ctx: RepositoryContext,
        test_output: str,
        iteration: int,
    ) -> tuple[AgentProposal, list[str]]:
        proposal = await self.llm.propose_patch(
            task_prompt=task_prompt,
            file_tree=repo_ctx.file_tree,
            file_contents=repo_ctx.file_contents,
            test_output=test_output,
            iteration=iteration,
            repo_summary=repo_ctx.summary,
        )
        edited_paths: list[str] = []
        for edit in proposal.edits:
            lines = await tools.edit_file(self.role, edit["path"], edit["content"])
            repo_ctx.file_contents[edit["path"]] = edit["content"]
            edited_paths.append(f"{edit['path']} ({lines} lines)")
        return proposal, edited_paths


class TestingAgent:
    role = AgentRole.TESTING_AGENT

    async def execute_tests(
        self,
        tools: ToolRegistry,
        test_command: str,
        on_output: OutputCallback | None = None,
    ) -> CommandResult:
        return await tools.run_tests(self.role, test_command, timeout=60, on_output=on_output)


class ReviewAgent:
    role = AgentRole.REVIEW_AGENT

    def __init__(self, llm: LLMClient):
        self.llm = llm

    async def review(
        self,
        tools: ToolRegistry,
        task_prompt: str,
        test_output: str,
        tests_passed: bool,
    ) -> tuple[ReviewReport, str, int, int, int]:
        diff_text, files_changed, lines_added, lines_removed = await tools.inspect_diff(self.role)
        report = await self.llm.review_patch(
            task_prompt=task_prompt,
            diff_text=diff_text,
            test_output=test_output,
            tests_passed=tests_passed,
            files_changed=files_changed,
        )
        return report, diff_text, files_changed, lines_added, lines_removed
