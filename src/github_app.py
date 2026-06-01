from __future__ import annotations

try:
    from github import Auth, Github, GithubIntegration
except ImportError:  # pragma: no cover - dependency presence is environment-specific
    Auth = Github = GithubIntegration = None

from src.config import CrewConfig
from src.models import ConsolidatedReview
from src.orchestrator import ReviewOrchestrator
from src.repository import prepare_remote_repository


class GitHubReviewService:
    def __init__(self, config: CrewConfig, orchestrator: ReviewOrchestrator | None = None) -> None:
        self._config = config
        self._orchestrator = orchestrator

    @property
    def orchestrator(self) -> ReviewOrchestrator:
        if self._orchestrator is None:
            self._orchestrator = ReviewOrchestrator(self._config)
        return self._orchestrator

    def _installation_client(self, installation_id: int) -> tuple[Github, str]:
        if Auth is None or Github is None or GithubIntegration is None:
            raise RuntimeError("PyGithub is not installed. Install project dependencies to use GitHub App mode.")
        if not self._config.github_app_id or not self._config.github_private_key:
            raise RuntimeError("GitHub App credentials are not configured.")
        app_auth = Auth.AppAuth(int(self._config.github_app_id), self._config.github_private_key)
        integration = GithubIntegration(auth=app_auth)
        token = integration.get_access_token(installation_id).token
        return Github(auth=Auth.Token(token)), token

    async def review_pull_request(self, payload: dict) -> ConsolidatedReview:
        installation_id = int(payload["installation"]["id"])
        github_client, token = self._installation_client(installation_id)
        pr_payload = payload["pull_request"]
        repo_full_name = payload["repository"]["full_name"]
        repo = github_client.get_repo(repo_full_name)
        pr = repo.get_pull(int(payload["number"]))

        prepared = prepare_remote_repository(
            head_clone_url=pr_payload["head"]["repo"]["clone_url"],
            head_sha=pr_payload["head"]["sha"],
            base_clone_url=pr_payload["base"]["repo"]["clone_url"],
            base_ref=pr_payload["base"]["ref"],
            auth_token=token,
        )
        try:
            snapshot = prepared.build_snapshot(
                title=pr_payload["title"],
                body=pr_payload.get("body") or "",
                repo_name=repo_full_name,
            )
            review = await self.orchestrator.review_pr(snapshot)
            pr.create_review(body=review.markdown, event="COMMENT")
            return review
        finally:
            prepared.cleanup()
