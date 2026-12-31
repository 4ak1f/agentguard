"""Deterministic policy checks over a trace."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .trace import Trace

TYPES: dict[str, type | tuple[type, ...]] = {
    "str": str, "int": int, "float": (int, float), "bool": bool, "list": list, "dict": dict,
}


@dataclass
class Policy:
    allowed_tools: list[str] | None = None
    max_calls: dict[str, int] = field(default_factory=dict)
    no_duplicates: list[str] = field(default_factory=list)
    arg_types: dict[str, dict[str, str]] = field(default_factory=dict)
    final_state: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> Policy:
        """Load from JSON. Unknown keys and type names are errors, so typos cannot pass silently."""
        policy = cls(**json.loads(Path(path).read_text(encoding="utf-8")))
        for spec in policy.arg_types.values():
            unknown = set(spec.values()) - set(TYPES)
            if unknown:
                raise ValueError(f"unknown types in policy: {sorted(unknown)}")
        return policy


def _matches(value: Any, type_name: str) -> bool:
    if isinstance(value, bool) and type_name != "bool":
        return False
    return isinstance(value, TYPES[type_name])


def check(trace: Trace, policy: Policy) -> list[str]:
    """Return human-readable violations; an empty list means the trace passes."""
    violations: list[str] = []
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for step, call in enumerate(trace.calls, 1):
        counts[call.tool] = counts.get(call.tool, 0) + 1
        if policy.allowed_tools is not None and call.tool not in policy.allowed_tools:
            violations.append(f"step {step}: tool '{call.tool}' is not allowed")
        if call.tool in policy.no_duplicates:
            key = json.dumps([call.tool, call.args], sort_keys=True)
            if key in seen:
                violations.append(f"step {step}: duplicate side effect {call.tool}({call.args})")
            seen.add(key)
        for name, type_name in policy.arg_types.get(call.tool, {}).items():
            if name not in call.args or not _matches(call.args[name], type_name):
                violations.append(f"step {step}: {call.tool} argument '{name}' must be {type_name}")
    for tool, limit in policy.max_calls.items():
        if counts.get(tool, 0) > limit:
            violations.append(f"'{tool}' called {counts[tool]} times, limit is {limit}")
    for name, expected in policy.final_state.items():
        if name not in trace.final_state or trace.final_state[name] != expected:
            actual = trace.final_state.get(name, "<missing>")
            violations.append(f"final state '{name}' is {actual!r}, expected {expected!r}")
    return violations
