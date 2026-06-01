from __future__ import annotations

import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from src.models import PullRequestSnapshot


def _run_git(args: list[str], cwd: Path | None = None) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


@dataclass(slots=True)
class PreparedRepository:
    repo_path: Path
    base_ref: str
    head_ref: str
    cleanup_path: Path | None = None

    def cleanup(self) -> None:
        if self.cleanup_path and self.cleanup_path.exists():
            shutil.rmtree(self.cleanup_path, ignore_errors=True)

    def build_snapshot(self, title: str, body: str, repo_name: str | None = None) -> PullRequestSnapshot:
        changed = [
            line
            for line in _run_git(["diff", "--name-only", f"{self.base_ref}...{self.head_ref}"], cwd=self.repo_path).splitlines()
            if line.strip()
        ]
        diffs = {
            path: _run_git(["diff", "--unified=80", f"{self.base_ref}...{self.head_ref}", "--", path], cwd=self.repo_path)
            for path in changed
        }
        return PullRequestSnapshot(
            repo_name=repo_name or self.repo_path.name,
            repo_path=self.repo_path,
            base_ref=self.base_ref,
            head_ref=self.head_ref,
            title=title,
            body=body,
            changed_files=changed,
            diffs=diffs,
        )


def prepare_local_repository(repo_path: str | Path, base_ref: str, head_ref: str) -> PreparedRepository:
    source = Path(repo_path).resolve()
    tempdir = Path(tempfile.mkdtemp(prefix="review-crew-local-"))
    _run_git(["clone", "--quiet", str(source), str(tempdir)])
    _run_git(["checkout", "--quiet", head_ref], cwd=tempdir)
    return PreparedRepository(repo_path=tempdir, base_ref=f"origin/{base_ref}", head_ref="HEAD", cleanup_path=tempdir)


def prepare_remote_repository(
    *,
    head_clone_url: str,
    head_sha: str,
    base_clone_url: str,
    base_ref: str,
    auth_token: str,
) -> PreparedRepository:
    tempdir = Path(tempfile.mkdtemp(prefix="review-crew-remote-"))
    authed_head_url = head_clone_url.replace("https://", f"https://x-access-token:{auth_token}@")
    authed_base_url = base_clone_url.replace("https://", f"https://x-access-token:{auth_token}@")
    _run_git(["clone", "--quiet", authed_head_url, str(tempdir)])
    _run_git(["checkout", "--quiet", head_sha], cwd=tempdir)
    if head_clone_url == base_clone_url:
        _run_git(["fetch", "--quiet", "origin", base_ref], cwd=tempdir)
        diff_base = "FETCH_HEAD"
    else:
        _run_git(["remote", "add", "base", authed_base_url], cwd=tempdir)
        _run_git(["fetch", "--quiet", "base", base_ref], cwd=tempdir)
        diff_base = "FETCH_HEAD"
    return PreparedRepository(repo_path=tempdir, base_ref=diff_base, head_ref="HEAD", cleanup_path=tempdir)
