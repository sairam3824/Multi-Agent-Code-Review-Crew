from __future__ import annotations

import asyncio
from pathlib import Path

from src.agent_loader import load_agent_definitions
from src.budget import BudgetTracker
from src.config import CrewConfig
from src.lead_reviewer import LeadReviewer
from src.models import AgentDefinition, ConsolidatedReview, CostEstimate, PullRequestSnapshot
from src.providers import ReviewerProvider, build_provider
from src.tools import ReviewToolExecutor


def _matches_pattern(path: str, pattern: str) -> bool:
    candidate = Path(path)
    if candidate.match(pattern):
        return True
    if pattern.startswith("**/"):
        return candidate.match(pattern[3:])
    return False


def _agent_matches_pr(agent: AgentDefinition, snapshot: PullRequestSnapshot) -> bool:
    if agent.name == "accessibility" and not snapshot.frontend_touched:
        return False
    return any(
        _matches_pattern(path, pattern)
        for path in snapshot.changed_files
        for pattern in agent.focus_files
    )


class ReviewOrchestrator:
    def __init__(self, config: CrewConfig, provider: ReviewerProvider | None = None) -> None:
        self._config = config
        self._provider = provider or build_provider(config)

    def select_agents(self, snapshot: PullRequestSnapshot) -> list[AgentDefinition]:
        return [agent for agent in load_agent_definitions(self._config.agent_dir) if _agent_matches_pr(agent, snapshot)]

    def estimate_cost(self, snapshot: PullRequestSnapshot) -> tuple[list[AgentDefinition], BudgetTracker, CostEstimate]:
        agents = self.select_agents(snapshot)
        budget = BudgetTracker(self._config)
        diff_text = "\n".join(snapshot.diffs.values())
        input_tokens = budget.estimate_tokens(snapshot.title + snapshot.body + diff_text) * max(1, len(agents))
        output_tokens = 1200 * max(1, len(agents)) + 1800
        return agents, budget, budget.estimate_cost(input_tokens=input_tokens, output_tokens=output_tokens)

    async def review_pr(self, snapshot: PullRequestSnapshot) -> ConsolidatedReview:
        selected_agents, budget, _ = self.estimate_cost(snapshot)
        tasks = [
            self._provider.run_agent(
                agent=agent,
                snapshot=snapshot,
                tools=ReviewToolExecutor(snapshot, self._config),
                budget=budget,
                max_tool_turns=self._config.max_tool_turns,
            )
            for agent in selected_agents
        ]
        agent_runs = await asyncio.gather(*tasks)
        all_findings = [finding for run in agent_runs for finding in run.findings]
        lead = LeadReviewer(self._provider)
        prioritized, markdown, budget_exhausted = await lead.compile_review(snapshot, all_findings, agent_runs, budget)
        cost_estimate = budget.estimate_cost(
            input_tokens=budget.spent_input_tokens,
            output_tokens=budget.spent_output_tokens,
        )
        return ConsolidatedReview(
            markdown=markdown,
            findings=prioritized,
            agent_runs=agent_runs,
            cost_estimate=cost_estimate,
            budget_exhausted=budget_exhausted,
        )
