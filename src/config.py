from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class PricingConfig:
    input_per_million_usd: float = 3.0
    output_per_million_usd: float = 15.0


@dataclass(slots=True)
class CrewConfig:
    agent_dir: Path = Path("agents")
    provider: str = "anthropic"
    review_model: str = "claude-sonnet-4-7"
    lead_model: str = "claude-sonnet-4-7"
    max_tool_turns: int = 10
    per_pr_token_budget: int = 120_000
    tool_rate_limits: dict[str, int] = field(
        default_factory=lambda: {
            "read_file": 20,
            "list_changed_files": 5,
            "get_diff": 20,
            "run_static_check": 6,
            "search_code": 10,
        }
    )
    pricing: PricingConfig = field(default_factory=PricingConfig)
    github_app_id: str | None = None
    github_private_key: str | None = None
    github_webhook_secret: str | None = None

    @classmethod
    def from_env(cls) -> "CrewConfig":
        app_key = os.getenv("GITHUB_APP_PRIVATE_KEY")
        if app_key and "\\n" in app_key:
            app_key = app_key.replace("\\n", "\n")
        return cls(
            agent_dir=Path(os.getenv("AGENT_DIR", "agents")),
            provider=os.getenv("LLM_PROVIDER", "anthropic"),
            review_model=os.getenv("REVIEW_MODEL", "claude-sonnet-4-7"),
            lead_model=os.getenv("LEAD_MODEL", os.getenv("REVIEW_MODEL", "claude-sonnet-4-7")),
            max_tool_turns=int(os.getenv("MAX_TOOL_TURNS", "10")),
            per_pr_token_budget=int(os.getenv("PER_PR_TOKEN_BUDGET", "120000")),
            github_app_id=os.getenv("GITHUB_APP_ID"),
            github_private_key=app_key,
            github_webhook_secret=os.getenv("GITHUB_WEBHOOK_SECRET"),
        )

