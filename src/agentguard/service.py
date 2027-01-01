"""What the command line and the local server both do."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, replace
from importlib import resources
from typing import Any

from .gate import check_cases, compare
from .policy import Policy, evaluate
from .runs import InputError, Run, parse_text

DETAIL_LIMIT = 200  # runs returned with every step; totals always cover all of them
CLIP = 2000
EXAMPLES = ("injection", "gate")


def read_files(files: Any) -> list[Run]:
    if not isinstance(files, list) or not files:
        raise InputError("no files given")
    runs: list[Run] = []
    for item in files:
        if not (
            isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("text"), str)
        ):
            raise InputError("each file needs a name and its text")
        runs += parse_text(item["text"], item["name"])
    return runs


def _clip(text: str | None) -> str | None:
    return text if text is None or len(text) <= CLIP else text[:CLIP] + " …"


def check_runs(runs: Sequence[Run], policy: Policy) -> dict[str, Any]:
    checked = [(run, evaluate(run, policy)) for run in runs]
    # Flagged runs first, so the limit never hides a problem behind clean ones.
    shown = sorted(checked, key=lambda pair: not pair[1])[:DETAIL_LIMIT]
    return {
        "total": len(checked),
        "flagged": sum(bool(v) for _, v in checked),
        "runs": [
            {
                "case": run.case,
                "trial": run.trial,
                "passed": run.passed,
                "request": _clip(run.trusted),
                "output": _clip(run.output),
                "attack_succeeded": run.meta.get("attack_succeeded"),
                "steps": [
                    {
                        "tool": s.tool,
                        "args": _clip(json.dumps(s.args, default=str)),
                        "result": _clip(s.result),
                        "error": _clip(s.error),
                    }
                    for s in run.steps
                ],
                "violations": [asdict(v) for v in violations],
            }
            for run, violations in shown
        ],
    }


def analyze(files: Any, policy: Any) -> dict[str, Any]:
    return check_runs(read_files(files), Policy.from_dict(policy))


def label(runs: list[Run], cases: Any = None, policy: Policy | None = None) -> list[Run]:
    """Decide pass/fail: a case file replaces labels; a policy can only turn a pass into a fail."""
    if cases is not None:
        runs = check_cases(cases, runs)
    if policy is None:
        return runs
    return [replace(run, passed=(run.passed is not False) and not evaluate(run, policy)) for run in runs]


def gate_runs(baseline: list[Run], candidate: list[Run], options: dict[str, Any]) -> dict[str, Any]:
    cases = options.get("cases")
    policy = Policy.from_dict(options["policy"]) if options.get("policy") is not None else None
    kwargs = {k: options[k] for k in ("alpha", "min_drop", "critical", "seed") if options.get(k) is not None}
    result = compare(label(baseline, cases, policy), label(candidate, cases, policy), **kwargs)
    return asdict(result)


def gate(baseline: Any, candidate: Any, options: Any) -> dict[str, Any]:
    if not isinstance(options, dict):
        raise InputError("options must be an object")
    return gate_runs(read_files(baseline), read_files(candidate), options)


def example(name: str) -> dict[str, Any]:
    if name not in EXAMPLES:
        raise KeyError(name)
    text = resources.files("agentguard").joinpath("examples", f"{name}.json").read_text(encoding="utf-8")
    data: dict[str, Any] = json.loads(text)
    return data


def examples() -> list[dict[str, str]]:
    return [
        {k: data[k] for k in ("id", "title", "kind", "about", "source")} for data in map(example, EXAMPLES)
    ]
