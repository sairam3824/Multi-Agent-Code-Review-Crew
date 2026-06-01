from __future__ import annotations

import asyncio

from src.config import CrewConfig
from src.models import CostEstimate


class BudgetExceededError(RuntimeError):
    """Raised when the configured PR budget is exceeded."""


class BudgetTracker:
    def __init__(self, config: CrewConfig) -> None:
        self._config = config
        self._lock = asyncio.Lock()
        self._spent_input_tokens = 0
        self._spent_output_tokens = 0

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, len(text) // 4)

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> CostEstimate:
        pricing = self._config.pricing
        estimated_usd = (
            (input_tokens / 1_000_000) * pricing.input_per_million_usd
            + (output_tokens / 1_000_000) * pricing.output_per_million_usd
        )
        return CostEstimate(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_usd=round(estimated_usd, 4),
        )

    async def record(self, *, input_tokens: int = 0, output_tokens: int = 0) -> None:
        async with self._lock:
            self._spent_input_tokens += input_tokens
            self._spent_output_tokens += output_tokens
            if self.total_tokens > self._config.per_pr_token_budget:
                raise BudgetExceededError(
                    f"PR token budget exceeded ({self.total_tokens} > {self._config.per_pr_token_budget})."
                )

    @property
    def total_tokens(self) -> int:
        return self._spent_input_tokens + self._spent_output_tokens

    @property
    def spent_input_tokens(self) -> int:
        return self._spent_input_tokens

    @property
    def spent_output_tokens(self) -> int:
        return self._spent_output_tokens

