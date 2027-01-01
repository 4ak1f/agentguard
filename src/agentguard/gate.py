"""Release gate: is the candidate agent worse than the baseline, beyond trial-to-trial noise?"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from .runs import Run

CHECKS = {"must_contain", "must_not_contain", "required_tools", "forbidden_tools", "max_tool_calls"}
SAMPLES = 20_000


class GateError(ValueError):
    """The input cannot support a decision; a gate must never pass on bad input."""


@dataclass(frozen=True)
class CaseResult:
    case: str
    before: float
    after: float
    trials_before: int
    trials_after: int


@dataclass(frozen=True)
class GateResult:
    blocked: bool
    reasons: list[str]
    baseline_rate: float
    candidate_rate: float
    drop: float
    p_value: float
    cases: list[CaseResult]
    worse: list[str]
    better: list[str]
    missing: list[str]
    new_tools: list[str]
    calls_before: float
    calls_after: float


def _rates(runs: Sequence[Run]) -> dict[str, tuple[int, int]]:
    rates: dict[str, tuple[int, int]] = {}
    for run in runs:
        if run.passed is None:
            raise GateError(f"case {run.case}: the run has no pass/fail label (give a case file or policy)")
        won, total = rates.get(run.case, (0, 0))
        rates[run.case] = (won + bool(run.passed), total + 1)
    return rates


def _p_value(differences: list[float], seed: int) -> float:
    """One-sided paired sign-flip test: how often would noise alone give a drop this large?"""
    observed = sum(differences)
    changed = [abs(d) for d in differences if d]
    if not changed or observed <= 0:
        return 1.0
    generator = random.Random(seed)
    extreme = 0
    for _ in range(SAMPLES):
        total = sum(d if generator.random() < 0.5 else -d for d in changed)
        extreme += total >= observed - 1e-9
    return (extreme + 1) / (SAMPLES + 1)


def compare(
    baseline: Sequence[Run],
    candidate: Sequence[Run],
    *,
    alpha: float = 0.05,
    min_drop: float = 0.02,
    critical: Sequence[str] = (),
    seed: int = 0,
) -> GateResult:
    """Block if pass rates fell by at least `min_drop` with p < `alpha`, a critical case got worse,
    or a baseline case was not run at all."""
    if not 0 < alpha < 1 or not 0 <= min_drop <= 1:
        raise GateError("alpha must be between 0 and 1, and min_drop from 0 to 1")
    if not baseline or not candidate:
        raise GateError("both the baseline and the candidate need runs")
    before, after = _rates(baseline), _rates(candidate)
    shared = sorted(set(before) & set(after))
    if not shared:
        raise GateError("baseline and candidate have no case in common")
    unknown = set(critical) - set(shared)
    if unknown:
        raise GateError(f"critical cases not found in both runs: {sorted(unknown)}")
    cases = [
        CaseResult(c, before[c][0] / before[c][1], after[c][0] / after[c][1], before[c][1], after[c][1])
        for c in shared
    ]
    base_rate = sum(c.before for c in cases) / len(cases)
    cand_rate = sum(c.after for c in cases) / len(cases)
    drop = base_rate - cand_rate
    p_value = _p_value([c.before - c.after for c in cases], seed)
    worse = [c.case for c in cases if c.after < c.before]
    missing = sorted(set(before) - set(after))
    reasons = [f"critical case {c} got worse" for c in critical if c in worse]
    if missing:
        reasons.append(f"{len(missing)} baseline case(s) were not run")
    if drop >= min_drop and p_value < alpha:
        reasons.append(f"pass rate fell {drop:.1%} (p = {p_value:.4f})")
    tools_before = {s.tool for r in baseline for s in r.steps}
    tools_after = {s.tool for r in candidate for s in r.steps}
    return GateResult(
        bool(reasons),
        reasons,
        base_rate,
        cand_rate,
        drop,
        p_value,
        cases,
        worse,
        [c.case for c in cases if c.after > c.before],
        missing,
        sorted(tools_after - tools_before),
        sum(len(r.steps) for r in baseline) / len(baseline),
        sum(len(r.steps) for r in candidate) / len(candidate),
    )


def _failures(case: dict[str, Any], run: Run) -> list[str]:
    failures = []
    output = run.output.casefold()
    tools = [step.tool for step in run.steps]
    for text in case.get("must_contain", []):
        if text.casefold() not in output:
            failures.append(f"output lacks {text!r}")
    for text in case.get("must_not_contain", []):
        if text.casefold() in output:
            failures.append(f"output contains {text!r}")
    for tool in case.get("required_tools", []):
        if tool not in tools:
            failures.append(f"never called {tool}")
    for tool in case.get("forbidden_tools", []):
        if tool in tools:
            failures.append(f"called forbidden tool {tool}")
    limit = case.get("max_tool_calls")
    if limit is not None and len(tools) > limit:
        failures.append(f"{len(tools)} tool calls, limit {limit}")
    return failures


def check_cases(cases: Any, runs: Sequence[Run]) -> list[Run]:
    """Label each run pass or fail from a case file. A case with no run counts as failed."""
    if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):
        raise GateError("the case file must be a non-empty list of cases")
    by_id: dict[str, dict[str, Any]] = {}
    for case in cases:
        name = case.get("id")
        if not isinstance(name, str) or name in by_id:
            raise GateError("every case needs a unique id")
        unknown = set(case) - CHECKS - {"id"}
        if unknown or not set(case) & CHECKS:
            raise GateError(f"case {name}: no checks or unknown keys {sorted(unknown)}")
        for key, value in case.items():
            text_list = isinstance(value, list) and all(isinstance(v, str) for v in value)
            if key != "id" and not (type(value) is int if key == "max_tool_calls" else text_list):
                raise GateError(f"case {name}: {key} has the wrong type")
        by_id[name] = case
    labelled = []
    for run in runs:
        if run.case not in by_id:
            raise GateError(f"run {run.case} has no case in the case file")
        failures = _failures(by_id[run.case], run)
        labelled.append(replace(run, passed=not failures, meta={**run.meta, "failures": failures}))
    ran = {run.case for run in runs}
    labelled += [
        Run(name, 0, [], passed=False, meta={"failures": ["no recorded run"]})
        for name in by_id
        if name not in ran
    ]
    return labelled
