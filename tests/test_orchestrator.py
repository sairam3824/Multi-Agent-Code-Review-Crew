from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from src.config import CrewConfig
from src.models import AgentDefinition, AgentRunResult, Finding, LineRange, PullRequestSnapshot, Severity
from src.orchestrator import ReviewOrchestrator
from src.providers import ReviewerProvider
from src.repository import prepare_local_repository
from src.tools import ReviewToolExecutor


@dataclass
class FakeProvider(ReviewerProvider):
    async def run_agent(
        self,
        agent: AgentDefinition,
        snapshot: PullRequestSnapshot,
        tools: ReviewToolExecutor,
        budget,
        max_tool_turns: int,
    ) -> AgentRunResult:
        findings: list[Finding] = []
        if agent.name == "security":
            findings.append(
                Finding(
                    file="app.py",
                    line_range=LineRange(8, 8),
                    severity=Severity.HIGH,
                    category="security",
                    message="shell=True enables command injection",
                    suggestion="avoid shell=True and pass argv",
                    confidence=0.95,
                    agent=agent.name,
                )
            )
        if agent.name == "test_coverage":
            findings.append(
                Finding(
                    file="app.py",
                    line_range=LineRange(8, 8),
                    severity=Severity.MEDIUM,
                    category="tests",
                    message="No regression test covers command execution safety",
                    suggestion="add a test for rejected shell metacharacters",
                    confidence=0.8,
                    agent=agent.name,
                )
            )
        if agent.name == "accessibility":
            findings.append(
                Finding(
                    file="web/button.tsx",
                    line_range=LineRange(2, 2),
                    severity=Severity.MEDIUM,
                    category="accessibility",
                    message="Clickable div is not keyboard accessible",
                    suggestion="use a button element or add full keyboard support",
                    confidence=0.9,
                    agent=agent.name,
                )
            )
        return AgentRunResult(agent_name=agent.name, findings=findings, reasoning_summary=f"{agent.name} checked its rubric.")

    async def draft_lead_review(self, snapshot, findings, agent_results, budget) -> str:
        details = "\n".join(
            f"<details><summary>{run.agent_name}</summary>\n\n{run.reasoning_summary}\n\n</details>" for run in agent_results
        )
        bullets = "\n".join(f"- {finding.agent}: {finding.message}" for finding in findings)
        return f"# Review\n\n{bullets}\n\n{details}"


def test_orchestrator_reviews_fixture_pr(fixture_repo) -> None:
    config = CrewConfig(agent_dir=Path(__file__).resolve().parents[1] / "agents")
    orchestrator = ReviewOrchestrator(config=config, provider=FakeProvider())
    prepared = prepare_local_repository(fixture_repo, "main", "feature")
    try:
        snapshot = prepared.build_snapshot("Fixture PR", "Testing", repo_name="fixture-repo")
        result = asyncio.run(orchestrator.review_pr(snapshot))
    finally:
        prepared.cleanup()

    agent_names = [run.agent_name for run in result.agent_runs]
    assert "security" in agent_names
    assert "accessibility" in agent_names
    assert len(result.findings) == 3
    assert "<details><summary>security</summary>" in result.markdown
    assert any(finding.file == "web/button.tsx" for finding in result.findings)


def test_accessibility_is_skipped_without_frontend_changes(tmp_path, monkeypatch) -> None:
    snapshot = PullRequestSnapshot(
        repo_name="backend-only",
        repo_path=tmp_path,
        base_ref="main",
        head_ref="feature",
        title="Backend only",
        body="",
        changed_files=["app.py"],
        diffs={"app.py": "@@ -1 +1 @@\n-print('old')\n+print('new')"},
    )
    config = CrewConfig(agent_dir=tmp_path.parent / "agents")
    repo_agents = [
        AgentDefinition("security", "security", ["**/*.py"], Severity.MEDIUM, ["get_diff"]),
        AgentDefinition("accessibility", "accessibility", ["**/*.tsx"], Severity.MEDIUM, ["get_diff"]),
    ]
    monkeypatch.setattr("src.orchestrator.load_agent_definitions", lambda _: repo_agents)
    orchestrator = ReviewOrchestrator(config=config, provider=FakeProvider())
    selected = orchestrator.select_agents(snapshot)

    assert [agent.name for agent in selected] == ["security"]
