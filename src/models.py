from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from pathlib import Path
from typing import Any


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def weight(self) -> int:
        return {
            Severity.LOW: 1,
            Severity.MEDIUM: 2,
            Severity.HIGH: 3,
            Severity.CRITICAL: 4,
        }[self]


@dataclass(slots=True)
class AgentDefinition:
    name: str
    system_prompt: str
    focus_files: list[str]
    severity_threshold: Severity
    tools: list[str]


@dataclass(slots=True)
class LineRange:
    start: int
    end: int

    @classmethod
    def from_value(cls, value: Any) -> "LineRange":
        try:
            if isinstance(value, dict):
                start = int(value.get("start", 1))
                end = int(value.get("end", value.get("start", 1)))
            elif isinstance(value, (list, tuple)) and value:
                start = int(value[0])
                end = int(value[1] if len(value) > 1 else value[0])
            elif isinstance(value, int):
                start = end = value
            else:
                start = end = 1
        except (TypeError, ValueError):
            start = end = 1
        start = max(1, start)
        end = max(start, end)
        return cls(start=start, end=end)

    def as_markdown(self) -> str:
        if self.start == self.end:
            return f"L{self.start}"
        return f"L{self.start}-L{self.end}"


@dataclass(slots=True)
class Finding:
    file: str
    line_range: LineRange
    severity: Severity
    category: str
    message: str
    suggestion: str
    confidence: float = 0.6
    agent: str = ""

    @property
    def score(self) -> float:
        return self.severity.weight * self.confidence

    @classmethod
    def from_dict(cls, payload: dict[str, Any], agent: str) -> "Finding":
        try:
            severity = Severity(str(payload.get("severity", "medium")).lower())
        except ValueError:
            severity = Severity.MEDIUM
        try:
            confidence = float(payload.get("confidence", 0.6))
        except (TypeError, ValueError):
            confidence = 0.6
        if math.isnan(confidence):
            confidence = 0.6
        confidence = min(1.0, max(0.0, confidence))
        return cls(
            file=str(payload.get("file", "")),
            line_range=LineRange.from_value(payload.get("line_range", 1)),
            severity=severity,
            category=str(payload.get("category", "general")),
            message=str(payload.get("message", "")).strip(),
            suggestion=str(payload.get("suggestion", "")).strip(),
            confidence=confidence,
            agent=agent,
        )


@dataclass(slots=True)
class AgentRunResult:
    agent_name: str
    findings: list[Finding] = field(default_factory=list)
    reasoning_summary: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    budget_exhausted: bool = False
    error: str | None = None


@dataclass(slots=True)
class CostEstimate:
    input_tokens: int
    output_tokens: int
    estimated_usd: float


@dataclass(slots=True)
class PullRequestSnapshot:
    repo_name: str
    repo_path: Path
    base_ref: str
    head_ref: str
    title: str
    body: str
    changed_files: list[str]
    diffs: dict[str, str]
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def frontend_touched(self) -> bool:
        frontend_suffixes = (".js", ".jsx", ".ts", ".tsx", ".css", ".html")
        return any(path.endswith(frontend_suffixes) for path in self.changed_files)

    def summary(self) -> dict[str, Any]:
        return {
            "repo_name": self.repo_name,
            "base_ref": self.base_ref,
            "head_ref": self.head_ref,
            "title": self.title,
            "body": self.body,
            "changed_files": self.changed_files,
        }


@dataclass(slots=True)
class ConsolidatedReview:
    markdown: str
    findings: list[Finding]
    agent_runs: list[AgentRunResult]
    cost_estimate: CostEstimate
    budget_exhausted: bool = False
