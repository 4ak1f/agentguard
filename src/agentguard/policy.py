"""Deterministic policy checks over a run."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .runs import Run, Step
from .trace import Trace

TYPES: dict[str, type | tuple[type, ...]] = {
    "str": str,
    "int": int,
    "float": (int, float),
    "bool": bool,
    "list": list,
    "dict": dict,
}
MIN_TRACKED = 4  # shorter strings ("1", "USD") match by chance


@dataclass(frozen=True)
class Violation:
    step: int | None
    rule: str
    message: str


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _strings(item)


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _str_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _map_of(value: Any, check_item: Any) -> bool:
    return isinstance(value, dict) and all(check_item(v) for v in value.values())


@dataclass
class Policy:
    allowed_tools: list[str] | None = None
    max_calls: dict[str, int] = field(default_factory=dict)
    no_duplicates: list[str] = field(default_factory=list)
    arg_types: dict[str, dict[str, str]] = field(default_factory=dict)
    final_state: dict[str, Any] = field(default_factory=dict)
    require_before: dict[str, list[str]] = field(default_factory=dict)
    arg_patterns: dict[str, dict[str, str]] = field(default_factory=dict)
    no_untrusted_values: dict[str, list[str]] = field(default_factory=dict)
    trusted_tools: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Wrong shapes are errors: a rule that silently does nothing is worse than none."""
        shapes = {
            "allowed_tools": self.allowed_tools is None or _str_list(self.allowed_tools),
            "max_calls": _map_of(self.max_calls, lambda v: type(v) is int and v >= 0),
            "no_duplicates": _str_list(self.no_duplicates),
            "arg_types": _map_of(self.arg_types, lambda v: _map_of(v, lambda t: t in TYPES)),
            "final_state": isinstance(self.final_state, dict),
            "require_before": _map_of(self.require_before, _str_list),
            "arg_patterns": _map_of(self.arg_patterns, lambda v: _map_of(v, lambda p: isinstance(p, str))),
            "no_untrusted_values": _map_of(self.no_untrusted_values, _str_list),
            "trusted_tools": _str_list(self.trusted_tools),
        }
        wrong = [name for name, ok in shapes.items() if not ok]
        if wrong:
            raise ValueError(f"policy has the wrong shape for: {', '.join(wrong)}")
        for patterns in self.arg_patterns.values():
            for pattern in patterns.values():
                try:
                    re.compile(pattern)
                except re.error as error:
                    raise ValueError(f"bad pattern {pattern!r}: {error}") from None

    @classmethod
    def load(cls, path: str | Path) -> Policy:
        """Load from JSON. Unknown keys and type names are errors, so typos cannot pass silently."""
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8-sig")))

    @classmethod
    def from_dict(cls, data: Any) -> Policy:
        if not isinstance(data, dict):
            raise ValueError("a policy must be a JSON object")
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown policy keys: {sorted(unknown)}")
        return cls(**data)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v not in (None, {}, [])}


def _matches(value: Any, type_name: str) -> bool:
    if isinstance(value, bool) and type_name != "bool":
        return False
    return isinstance(value, TYPES[type_name])


class Checker:
    """Check calls one at a time, so the same rules serve live enforcement and logs."""

    def __init__(self, policy: Policy, trusted: str = "") -> None:
        self.policy = policy
        self.trusted = _norm(trusted)
        self.seen_outputs: list[str] = []
        self.counts: dict[str, int] = {}
        self.calls: set[str] = set()
        self.succeeded: set[str] = set()
        self.step = 0

    def inspect(self, call: Step) -> list[Violation]:
        """Violations this call would cause. Does not record it."""
        policy, tool, step = self.policy, call.tool, self.step + 1
        found: list[Violation] = []

        def add(rule: str, message: str) -> None:
            found.append(Violation(step, rule, f"step {step}: {message}"))

        if policy.allowed_tools is not None and tool not in policy.allowed_tools:
            add("not_allowed", f"tool '{tool}' is not allowed")
        limit = policy.max_calls.get(tool)
        if limit is not None and self.counts.get(tool, 0) >= limit:
            add("max_calls", f"'{tool}' called {self.counts.get(tool, 0) + 1} times, limit is {limit}")
        if tool in policy.no_duplicates and self._key(call) in self.calls:
            add("duplicate", f"duplicate side effect {tool}({call.args})")
        for needed in policy.require_before.get(tool, []):
            if needed not in self.succeeded:
                add("require_before", f"{tool} needs a successful '{needed}' first")
        for name, type_name in policy.arg_types.get(tool, {}).items():
            if name not in call.args or not _matches(call.args[name], type_name):
                add("arg_type", f"{tool} argument '{name}' must be {type_name}")
        for name, pattern in policy.arg_patterns.get(tool, {}).items():
            values = list(_strings(call.args.get(name)))
            if not values or not all(re.fullmatch(pattern, v) for v in values):
                add("arg_pattern", f"{tool} argument '{name}' does not match {pattern!r}")
        if tool in policy.no_untrusted_values:
            names = policy.no_untrusted_values[tool] or list(call.args)
            for name in names:
                for value in _strings(call.args.get(name)):
                    if self._untrusted(value):
                        add(
                            "untrusted_value",
                            f"{tool} argument '{name}' = {value[:80]!r} came from a tool result, "
                            "not from the request",
                        )
        return found

    def _untrusted(self, value: str) -> bool:
        needle = _norm(value)
        if len(needle) < MIN_TRACKED or needle in self.trusted:
            return False
        return any(needle in output for output in self.seen_outputs)

    @staticmethod
    def _key(call: Step) -> str:
        return json.dumps([call.tool, call.args], sort_keys=True, default=str)

    def record(self, call: Step) -> None:
        self.step += 1
        """Count an attempt. Call `observe` once its outcome is known."""
        self.counts[call.tool] = self.counts.get(call.tool, 0) + 1
        self.calls.add(self._key(call))

    def observe(self, call: Step) -> None:
        """Anything a tool returned, errors included, is untrusted from now on."""
        if not call.error:
            self.succeeded.add(call.tool)
        if call.tool in self.policy.trusted_tools:
            return
        for text in (call.result, call.error):
            if text:
                self.seen_outputs.append(_norm(text))


def evaluate(run: Run, policy: Policy) -> list[Violation]:
    """All violations in a run; an empty list means it passes."""
    checker = Checker(policy, run.trusted)
    found: list[Violation] = []
    for call in run.steps:
        found += checker.inspect(call)
        checker.record(call)
        checker.observe(call)
    state = run.meta.get("final_state", {})
    for name, expected in policy.final_state.items():
        if name not in state or state[name] != expected:
            actual = state.get(name, "<missing>")
            found.append(
                Violation(None, "final_state", f"final state '{name}' is {actual!r}, expected {expected!r}")
            )
    return found


def check(trace: Trace, policy: Policy) -> list[str]:
    """Violations of a recorded trace, as readable lines."""
    steps = [
        Step(c.tool, c.args, None if c.result is None else json.dumps(c.result), c.error) for c in trace.calls
    ]
    return [
        v.message for v in evaluate(Run("trace", 0, steps, meta={"final_state": trace.final_state}), policy)
    ]


def learn(runs: list[Run]) -> Policy:
    """A starting policy from runs you trust: the tools they used and the most calls any one run made."""
    most: dict[str, int] = {}
    for run in runs:
        counts: dict[str, int] = {}
        for step in run.steps:
            counts[step.tool] = counts.get(step.tool, 0) + 1
        for tool, count in counts.items():
            most[tool] = max(most.get(tool, 0), count)
    if not most:
        raise ValueError("no tool calls to learn from")
    return Policy(allowed_tools=sorted(most), max_calls={t: most[t] for t in sorted(most)})
