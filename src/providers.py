from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

try:
    from anthropic import AsyncAnthropic
except ImportError:  # pragma: no cover - dependency presence is environment-specific
    AsyncAnthropic = None

from src.budget import BudgetExceededError, BudgetTracker
from src.config import CrewConfig
from src.models import AgentDefinition, AgentRunResult, Finding, PullRequestSnapshot
from src.tools import ReviewToolExecutor, build_tool_specs


JSON_BLOCK_RE = re.compile(r"```json\s*(.*?)```", re.DOTALL)


def _extract_json_payload(text: str) -> dict[str, Any]:
    match = JSON_BLOCK_RE.search(text)
    candidate = match.group(1) if match else text
    return json.loads(candidate)


def _build_user_prompt(agent: AgentDefinition, snapshot: PullRequestSnapshot) -> str:
    diff_preview = "\n\n".join(
        f"FILE: {path}\n{snapshot.diffs[path][:4000]}" for path in snapshot.changed_files[:8]
    )
    return f"""
Review the pull request below and return JSON only with this shape:
{{
  "reasoning_summary": "short rationale summary",
  "findings": [
    {{
      "file": "relative/path.py",
      "line_range": {{"start": 10, "end": 12}},
      "severity": "low|medium|high|critical",
      "category": "security|performance|...",
      "message": "what is wrong",
      "suggestion": "how to fix it",
      "confidence": 0.0
    }}
  ]
}}

Rules:
- Only emit findings at or above the configured threshold of {agent.severity_threshold.value}.
- Use tools when you need more context. Do not exceed 10 findings.
- If there are no actionable findings, return an empty findings list.

PR summary:
{json.dumps(snapshot.summary(), indent=2)}

Diff preview:
{diff_preview}
""".strip()


class ReviewerProvider(ABC):
    @abstractmethod
    async def run_agent(
        self,
        agent: AgentDefinition,
        snapshot: PullRequestSnapshot,
        tools: ReviewToolExecutor,
        budget: BudgetTracker,
        max_tool_turns: int,
    ) -> AgentRunResult:
        raise NotImplementedError

    @abstractmethod
    async def draft_lead_review(
        self,
        snapshot: PullRequestSnapshot,
        findings: list[Finding],
        agent_results: list[AgentRunResult],
        budget: BudgetTracker,
    ) -> str:
        raise NotImplementedError


@dataclass(slots=True)
class AnthropicReviewerProvider(ReviewerProvider):
    config: CrewConfig
    client: Any | None = None

    def __post_init__(self) -> None:
        if self.client is None:
            if AsyncAnthropic is None:
                raise RuntimeError("anthropic is not installed. Install project dependencies to use the live reviewer.")
            self.client = AsyncAnthropic()

    async def run_agent(
        self,
        agent: AgentDefinition,
        snapshot: PullRequestSnapshot,
        tools: ReviewToolExecutor,
        budget: BudgetTracker,
        max_tool_turns: int,
    ) -> AgentRunResult:
        messages: list[dict[str, Any]] = [{"role": "user", "content": _build_user_prompt(agent, snapshot)}]
        tool_specs = [spec for spec in build_tool_specs() if spec["name"] in set(agent.tools)]
        input_estimate = budget.estimate_tokens(agent.system_prompt + messages[0]["content"])
        await budget.record(input_tokens=input_estimate)

        try:
            for _ in range(max_tool_turns):
                response = await self.client.messages.create(
                    model=self.config.review_model,
                    system=agent.system_prompt,
                    max_tokens=1800,
                    tools=tool_specs,
                    messages=messages,
                )
                usage = getattr(response, "usage", None)
                if usage is not None:
                    await budget.record(
                        input_tokens=int(getattr(usage, "input_tokens", 0)),
                        output_tokens=int(getattr(usage, "output_tokens", 0)),
                    )

                assistant_content = response.content
                messages.append({"role": "assistant", "content": assistant_content})
                tool_uses = [block for block in assistant_content if getattr(block, "type", "") == "tool_use"]
                if not tool_uses:
                    text_chunks = [block.text for block in assistant_content if getattr(block, "type", "") == "text"]
                    payload = _extract_json_payload("\n".join(text_chunks))
                    findings = [
                        Finding.from_dict(item, agent.name)
                        for item in payload.get("findings", [])
                        if isinstance(item, dict)
                    ]
                    return AgentRunResult(
                        agent_name=agent.name,
                        findings=findings,
                        reasoning_summary=str(payload.get("reasoning_summary", "")).strip(),
                        tokens_in=int(getattr(usage, "input_tokens", 0)) if usage is not None else 0,
                        tokens_out=int(getattr(usage, "output_tokens", 0)) if usage is not None else 0,
                    )

                tool_result_blocks = []
                for tool_use in tool_uses:
                    result = await tools.execute(tool_use.name, dict(tool_use.input))
                    tool_result_blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use.id,
                            "content": ReviewToolExecutor.serialize(result),
                        }
                    )
                messages.append({"role": "user", "content": tool_result_blocks})
        except BudgetExceededError:
            return AgentRunResult(agent_name=agent.name, budget_exhausted=True, error="Budget exceeded during agent run.")
        except Exception as exc:  # pragma: no cover - defensive path
            return AgentRunResult(agent_name=agent.name, error=str(exc))

        return AgentRunResult(agent_name=agent.name, error="Max tool turns reached without a final answer.")

    async def draft_lead_review(
        self,
        snapshot: PullRequestSnapshot,
        findings: list[Finding],
        agent_results: list[AgentRunResult],
        budget: BudgetTracker,
    ) -> str:
        prompt = {
            "snapshot": snapshot.summary(),
            "top_findings": [
                {
                    "agent": item.agent,
                    "file": item.file,
                    "line_range": item.line_range.as_markdown(),
                    "severity": item.severity.value,
                    "category": item.category,
                    "message": item.message,
                    "suggestion": item.suggestion,
                    "confidence": item.confidence,
                }
                for item in findings
            ],
            "agent_reasoning": [
                {"agent": run.agent_name, "reasoning_summary": run.reasoning_summary, "findings": len(run.findings)}
                for run in agent_results
            ],
        }
        prompt_text = (
            "Draft a single Markdown pull request review with: an overall verdict, top findings as bullets, "
            "and one <details> section per agent containing its reasoning summary and findings. "
            "Be concise and actionable.\n\n"
            f"{json.dumps(prompt, indent=2)}"
        )
        await budget.record(input_tokens=budget.estimate_tokens(prompt_text))
        response = await self.client.messages.create(
            model=self.config.lead_model,
            max_tokens=1600,
            messages=[{"role": "user", "content": prompt_text}],
        )
        usage = getattr(response, "usage", None)
        if usage is not None:
            await budget.record(
                input_tokens=int(getattr(usage, "input_tokens", 0)),
                output_tokens=int(getattr(usage, "output_tokens", 0)),
            )
        return "\n".join(block.text for block in response.content if getattr(block, "type", "") == "text").strip()


def build_provider(config: CrewConfig) -> ReviewerProvider:
    if config.provider != "anthropic":
        raise ValueError(f"Unsupported provider: {config.provider}")
    return AnthropicReviewerProvider(config=config)
