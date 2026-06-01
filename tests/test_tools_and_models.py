from __future__ import annotations

import asyncio

import pytest

from src.config import CrewConfig
from src.models import Finding, LineRange, PullRequestSnapshot, Severity
from src.tools import ReviewToolExecutor


def test_finding_from_dict_handles_noisy_model_output() -> None:
    finding = Finding.from_dict(
        {
            "file": "app.py",
            "line_range": {"start": "10", "end": "8"},
            "severity": "blocker",
            "message": "Something risky",
            "suggestion": "Fix it",
            "confidence": "2.5",
        },
        agent="security",
    )

    assert finding.severity == Severity.MEDIUM
    assert finding.line_range == LineRange(10, 10)
    assert finding.confidence == 1.0


def test_read_file_rejects_sibling_path_with_same_prefix(tmp_path) -> None:
    repo = tmp_path / "repo"
    sibling = tmp_path / "repo-secret"
    repo.mkdir()
    sibling.mkdir()
    (sibling / "secret.txt").write_text("private", encoding="utf-8")
    snapshot = PullRequestSnapshot(
        repo_name="demo",
        repo_path=repo,
        base_ref="main",
        head_ref="HEAD",
        title="Demo",
        body="",
        changed_files=[],
        diffs={},
    )
    tools = ReviewToolExecutor(snapshot, CrewConfig())

    with pytest.raises(ValueError, match="outside the repository"):
        asyncio.run(tools.execute("read_file", {"path": "../repo-secret/secret.txt"}))
