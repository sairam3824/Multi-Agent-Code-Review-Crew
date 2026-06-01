from __future__ import annotations

import asyncio
import json
import shutil
from pathlib import Path

from src.config import CrewConfig
from src.models import PullRequestSnapshot


def build_tool_specs() -> list[dict]:
    return [
        {
            "name": "read_file",
            "description": "Read a file from the checked out PR head revision.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "list_changed_files",
            "description": "List the files changed by this pull request.",
            "input_schema": {"type": "object", "properties": {}},
        },
        {
            "name": "get_diff",
            "description": "Get the unified diff for a changed file.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "run_static_check",
            "description": "Run a repository-local static analysis tool against a file or directory.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "tool": {"type": "string", "enum": ["bandit", "ruff", "semgrep", "eslint"]},
                    "path": {"type": "string"},
                },
                "required": ["tool", "path"],
            },
        },
        {
            "name": "search_code",
            "description": "Search the checked out repo using a regular expression.",
            "input_schema": {
                "type": "object",
                "properties": {"regex": {"type": "string"}},
                "required": ["regex"],
            },
        },
    ]


class ToolRateLimiter:
    def __init__(self, config: CrewConfig) -> None:
        self._limits = dict(config.tool_rate_limits)
        self._counts = {name: 0 for name in self._limits}

    def check(self, tool_name: str) -> None:
        limit = self._limits.get(tool_name, 0)
        count = self._counts.get(tool_name, 0) + 1
        if limit and count > limit:
            raise RuntimeError(f"Tool rate limit exceeded for {tool_name} ({count}/{limit}).")
        self._counts[tool_name] = count


class ReviewToolExecutor:
    def __init__(self, snapshot: PullRequestSnapshot, config: CrewConfig) -> None:
        self._snapshot = snapshot
        self._config = config
        self._limiter = ToolRateLimiter(config)

    async def execute(self, tool_name: str, payload: dict) -> dict:
        handlers = {
            "read_file": self._read_file,
            "list_changed_files": self._list_changed_files,
            "get_diff": self._get_diff,
            "run_static_check": self._run_static_check,
            "search_code": self._search_code,
        }
        if tool_name not in handlers:
            raise ValueError(f"Unsupported tool: {tool_name}")
        self._limiter.check(tool_name)
        handler = handlers[tool_name]
        return await handler(payload)

    def _resolve_repo_path(self, path: str) -> tuple[Path, str]:
        repo_root = self._snapshot.repo_path.resolve()
        target = (repo_root / path).resolve()
        try:
            relative_path = target.relative_to(repo_root)
        except ValueError as exc:
            raise ValueError("Requested path is outside the repository checkout.") from exc
        return target, relative_path.as_posix() or "."

    async def _read_file(self, payload: dict) -> dict:
        target, relative_path = self._resolve_repo_path(str(payload["path"]))
        if not target.exists():
            return {"path": relative_path, "status": "missing", "content": ""}
        if not target.is_file():
            return {"path": relative_path, "status": "not_file", "content": ""}
        return {"path": relative_path, "content": target.read_text(errors="replace")}

    async def _list_changed_files(self, _: dict) -> dict:
        return {"files": self._snapshot.changed_files}

    async def _get_diff(self, payload: dict) -> dict:
        relative_path = str(payload["path"])
        return {"path": relative_path, "diff": self._snapshot.diffs.get(relative_path, "")}

    async def _run_static_check(self, payload: dict) -> dict:
        tool = str(payload["tool"])
        _, path = self._resolve_repo_path(str(payload["path"]))
        executable = shutil.which(tool)
        if executable is None:
            return {"tool": tool, "path": path, "status": "unavailable", "results": f"{tool} is not installed."}

        command = {
            "bandit": [tool, "-q", "-r", path],
            "ruff": [tool, "check", path],
            "semgrep": [tool, "scan", "--config", "auto", path],
            "eslint": [tool, path, "-f", "json"],
        }[tool]
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=self._snapshot.repo_path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        return {
            "tool": tool,
            "path": path,
            "status": "ok" if process.returncode in {0, 1} else "error",
            "returncode": process.returncode,
            "results": stdout.decode() or stderr.decode(),
        }

    async def _search_code(self, payload: dict) -> dict:
        regex = str(payload["regex"])
        if shutil.which("rg") is None:
            process = await asyncio.create_subprocess_exec(
                "grep",
                "-RInE",
                regex,
                ".",
                cwd=self._snapshot.repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        else:
            process = await asyncio.create_subprocess_exec(
                "rg",
                "-n",
                "--hidden",
                "--glob",
                "!.git",
                regex,
                ".",
                cwd=self._snapshot.repo_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        stdout, stderr = await process.communicate()
        return {
            "regex": regex,
            "status": "ok" if process.returncode in {0, 1} else "error",
            "matches": stdout.decode().splitlines(),
            "stderr": stderr.decode(),
        }

    @staticmethod
    def serialize(result: dict) -> str:
        return json.dumps(result, ensure_ascii=True)
