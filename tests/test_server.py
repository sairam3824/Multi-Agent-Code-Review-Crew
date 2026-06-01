from __future__ import annotations

import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from server.main import app
from src.models import ConsolidatedReview, CostEstimate


class StubService:
    async def review_pull_request(self, payload: dict) -> ConsolidatedReview:
        return ConsolidatedReview(
            markdown="# Review",
            findings=[],
            agent_runs=[],
            cost_estimate=CostEstimate(input_tokens=10, output_tokens=10, estimated_usd=0.0002),
            budget_exhausted=False,
        )


def test_github_webhook_processes_pull_request(monkeypatch) -> None:
    payload = {
        "action": "opened",
        "number": 7,
        "installation": {"id": 1},
        "repository": {"full_name": "octo/demo"},
        "pull_request": {
            "title": "Demo PR",
            "body": "",
            "head": {"sha": "abc123", "repo": {"clone_url": "https://github.com/octo/demo.git"}},
            "base": {"ref": "main", "repo": {"clone_url": "https://github.com/octo/demo.git"}},
        },
    }
    monkeypatch.setattr("server.main.service", StubService())
    monkeypatch.setattr("server.main.config.github_webhook_secret", "secret")
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()

    client = TestClient(app)
    response = client.post(
        "/webhooks/github",
        content=body,
        headers={
            "X-GitHub-Event": "pull_request",
            "X-Hub-Signature-256": signature,
            "Content-Type": "application/json",
        },
    )

    assert response.status_code == 200
    assert response.json()["status"] == "processed"


def test_github_webhook_rejects_invalid_json(monkeypatch) -> None:
    monkeypatch.setattr("server.main.config.github_webhook_secret", None)
    client = TestClient(app)

    response = client.post(
        "/webhooks/github",
        content=b"{not-json",
        headers={"X-GitHub-Event": "pull_request", "Content-Type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid JSON payload."
