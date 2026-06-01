from __future__ import annotations

import hashlib
import hmac
import json

from fastapi import FastAPI, Header, HTTPException, Request

from src.config import CrewConfig
from src.github_app import GitHubReviewService


app = FastAPI(title="Multi-Agent Code Review Crew")
config = CrewConfig.from_env()
service = GitHubReviewService(config)


def _verify_signature(secret: str | None, body: bytes, signature_header: str | None) -> None:
    if not secret:
        return
    if not signature_header:
        raise HTTPException(status_code=401, detail="Missing X-Hub-Signature-256 header.")
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature_header):
        raise HTTPException(status_code=401, detail="Invalid webhook signature.")


@app.get("/healthz")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhooks/github")
async def github_webhook(
    request: Request,
    x_github_event: str = Header(default=""),
    x_hub_signature_256: str | None = Header(default=None),
) -> dict[str, str]:
    body = await request.body()
    _verify_signature(config.github_webhook_secret, body, x_hub_signature_256)
    try:
        payload = json.loads(body.decode())
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload.") from exc
    if x_github_event != "pull_request":
        return {"status": "ignored", "reason": f"unsupported event {x_github_event}"}
    if payload.get("action") not in {"opened", "synchronize"}:
        return {"status": "ignored", "reason": f"unsupported action {payload.get('action')}"}
    review = await service.review_pull_request(payload)
    return {
        "status": "processed",
        "findings": str(len(review.findings)),
        "budget_exhausted": str(review.budget_exhausted).lower(),
    }
