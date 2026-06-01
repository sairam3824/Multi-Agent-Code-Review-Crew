from __future__ import annotations

import re
from difflib import SequenceMatcher

from src.budget import BudgetExceededError, BudgetTracker
from src.models import AgentRunResult, Finding, PullRequestSnapshot
from src.providers import ReviewerProvider


def _normalize_message(message: str) -> str:
    return re.sub(r"\W+", " ", message.lower()).strip()


def dedupe_findings(findings: list[Finding]) -> list[Finding]:
    deduped: list[Finding] = []
    for finding in sorted(findings, key=lambda item: item.score, reverse=True):
        duplicate = False
        for existing in deduped:
            same_file = existing.file == finding.file
            same_line = existing.line_range.start == finding.line_range.start
            similar = SequenceMatcher(
                None,
                _normalize_message(existing.message),
                _normalize_message(finding.message),
            ).ratio() >= 0.82
            if same_file and same_line and similar:
                duplicate = True
                break
        if not duplicate:
            deduped.append(finding)
    return deduped


def prioritize_findings(findings: list[Finding], limit: int = 10) -> list[Finding]:
    return sorted(findings, key=lambda item: item.score, reverse=True)[:limit]


def fallback_markdown(snapshot: PullRequestSnapshot, findings: list[Finding], agent_runs: list[AgentRunResult], budget_exhausted: bool) -> str:
    status = "Budget exceeded before a full review completed." if budget_exhausted else "Review completed."
    lines = [
        f"# Multi-Agent Review for `{snapshot.title}`",
        "",
        status,
        "",
        "## Top findings",
    ]
    if findings:
        for finding in findings:
            lines.append(
                f"- **{finding.severity.value.upper()}** `{finding.file}` {finding.line_range.as_markdown()}: "
                f"{finding.message} Suggested fix: {finding.suggestion}"
            )
    else:
        lines.append("- No actionable findings above the configured thresholds.")

    lines.extend(["", "## Agent details"])
    for run in agent_runs:
        lines.append(f"<details><summary>{run.agent_name} ({len(run.findings)} findings)</summary>")
        lines.append("")
        lines.append(run.reasoning_summary or run.error or "No additional notes.")
        lines.append("")
        if run.findings:
            for finding in run.findings:
                lines.append(
                    f"- `{finding.file}` {finding.line_range.as_markdown()} [{finding.severity.value}] {finding.message}"
                )
        lines.append("</details>")
        lines.append("")
    return "\n".join(lines).strip()


class LeadReviewer:
    def __init__(self, provider: ReviewerProvider) -> None:
        self._provider = provider

    async def compile_review(
        self,
        snapshot: PullRequestSnapshot,
        findings: list[Finding],
        agent_runs: list[AgentRunResult],
        budget: BudgetTracker,
    ) -> tuple[list[Finding], str, bool]:
        deduped = dedupe_findings(findings)
        prioritized = prioritize_findings(deduped)
        budget_exhausted = any(run.budget_exhausted for run in agent_runs)
        try:
            markdown = await self._provider.draft_lead_review(snapshot, prioritized, agent_runs, budget)
        except BudgetExceededError:
            budget_exhausted = True
            markdown = fallback_markdown(snapshot, prioritized, agent_runs, budget_exhausted=True)
        except Exception:
            markdown = fallback_markdown(snapshot, prioritized, agent_runs, budget_exhausted=budget_exhausted)
        return prioritized, markdown, budget_exhausted

