from __future__ import annotations

from pathlib import Path

import yaml

from src.models import AgentDefinition, Severity


def load_agent_definitions(agent_dir: Path) -> list[AgentDefinition]:
    definitions: list[AgentDefinition] = []
    for path in sorted(agent_dir.glob("*.yaml")):
        payload = yaml.safe_load(path.read_text())
        definitions.append(
            AgentDefinition(
                name=str(payload["name"]),
                system_prompt=str(payload["system_prompt"]).strip(),
                focus_files=list(payload.get("focus_files", ["**/*"])),
                severity_threshold=Severity(str(payload.get("severity_threshold", "medium")).lower()),
                tools=list(payload.get("tools", [])),
            )
        )
    return definitions

