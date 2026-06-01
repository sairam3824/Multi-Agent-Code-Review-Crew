from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest


FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "pr"
WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
collect_ignore_glob = ["fixtures/pr/base/tests/test_*.py", "fixtures/pr/head/tests/test_*.py"]

if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))


def _copy_tree(source: Path, destination: Path) -> None:
    for path in source.rglob("*"):
        if path.is_dir():
            continue
        target = destination / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def _run_git(args: list[str], cwd: Path) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture()
def fixture_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "fixture-repo"
    repo.mkdir()
    _copy_tree(FIXTURE_ROOT / "base", repo)
    _run_git(["init"], repo)
    _run_git(["config", "user.name", "Codex"], repo)
    _run_git(["config", "user.email", "codex@example.com"], repo)
    _run_git(["checkout", "-b", "main"], repo)
    _run_git(["add", "."], repo)
    _run_git(["commit", "-m", "base"], repo)

    _run_git(["checkout", "-b", "feature"], repo)
    _copy_tree(FIXTURE_ROOT / "head", repo)
    _run_git(["add", "."], repo)
    _run_git(["commit", "-m", "head"], repo)
    return repo
