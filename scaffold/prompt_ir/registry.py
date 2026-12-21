"""In-memory tool registry. Tool schemas are JSON Schema (MCP inputSchema style). Mock fixtures only."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from .schema import SideEffectLevel, _M

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tools.json"


class Tool(_M):
    name: str
    target_system: str
    side_effect_level: SideEffectLevel | None = None  # None = undeclared; the linter rejects it
    input_schema: dict[str, Any]


class Registry:
    def __init__(self, tools=()):
        self._t: dict[str, Tool] = {}
        for t in tools:
            self.add(t)

    def add(self, tool: Tool) -> None:
        Draft202012Validator.check_schema(tool.input_schema)  # a broken tool schema fails at load, not at lint
        self._t[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._t.get(name)

    def names(self) -> set[str]:
        return set(self._t)

    @classmethod
    def load(cls, path: Path = FIXTURE) -> "Registry":
        return cls(Tool(**d) for d in json.loads(Path(path).read_text(encoding="utf-8")))
