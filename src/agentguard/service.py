"""What the command line and the local server both do."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import asdict, replace
from importlib import resources
from pathlib import Path
from typing import Any

from .audit import AGENTS
from .gate import check_cases, compare
from .policy import Policy, evaluate
from .runs import InputError, Run, parse_text
from .safety import Finding, LoopDetector, inspect_call, redact
from .sessions import default_folders

SCAN_SESSIONS = 100
SCAN_CALLS = 3000  # per session, sent to the browser; totals cover everything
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


def _verdict(found: list[Finding]) -> str:
    if not found:
        return "pass"
    return "deny" if any(f.severity == "block" for f in found) else "ask"


def inspect(call: Any) -> dict[str, Any]:
    """One command typed into the interface."""
    if not isinstance(call, dict) or not isinstance(call.get("command"), str):
        raise InputError("send a command as text")
    found = inspect_call("Bash", {"command": call["command"]})
    return {"verdict": _verdict(found), "findings": [asdict(f) for f in found]}


def scan(files: Any) -> dict[str, Any]:
    """Uploaded session logs, judged by the built-in rules. One bad file does not hide the others."""
    if not isinstance(files, list) or not files:
        raise InputError("no files given")
    sessions: list[dict[str, Any]] = []
    totals = {"sessions": 0, "calls": 0, "deny": 0, "ask": 0, "unreadable": 0}
    problem = ""
    for item in files:
        try:
            runs = read_files([item])
        except InputError as error:
            totals["unreadable"] += 1
            problem = str(error)
            continue
        for run in runs:
            loop, calls = LoopDetector(), []
            for step in run.steps:
                found = inspect_call(step.tool, step.args)
                if loop.record(step.tool, step.args, step.result) and loop.count == loop.limit:
                    found.append(Finding("loop", "ask", f"the same result {loop.limit} times in a row"))
                verdict = _verdict(found)
                if verdict != "pass":
                    totals[verdict] += 1
                text = step.args.get("command") or step.args.get("path") or step.args.get("file_path")
                calls.append(
                    {
                        "tool": step.tool,
                        "text": redact(text if isinstance(text, str) else json.dumps(step.args, default=str)),
                        "verdict": verdict,
                        "reasons": [f.message for f in found],
                    }
                )
            totals["sessions"] += 1
            totals["calls"] += len(calls)
            flagged = [c for c in calls if c["verdict"] != "pass"]
            sessions.append(
                {"name": run.case, "size": len(calls), "flagged": len(flagged), "calls": calls[:SCAN_CALLS]}
            )
    if not sessions:
        raise InputError(problem or "no readable sessions")
    sessions.sort(key=lambda s: -s["flagged"])
    return {"totals": totals, "sessions": sessions[:SCAN_SESSIONS]}


def incidents() -> list[dict[str, Any]]:
    """Reported deletions, rebuilt from the linked issues."""
    path = resources.files("agentguard").joinpath("examples", "incidents.json")
    data: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def measured() -> dict[str, Any]:
    """Positions of findings in the public sessions used for measurement."""
    path = resources.files("agentguard").joinpath("examples", "measured.json")
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


LOCAL_BYTES = 60 * 1024 * 1024


def _saved() -> dict[str, list[Path]]:
    """Session files in the folders coding agents write to."""
    return {name: sorted(folder.rglob("*.jsonl")) for name, folder in default_folders().items()}


def local() -> dict[str, Any]:
    """Which agents have sessions on this computer. Reads names only."""
    return {"found": [{"agent": name, "sessions": len(files)} for name, files in _saved().items() if files]}


def scan_local() -> dict[str, Any]:
    """Judge this computer's newest sessions, within limits, and say how many were left out."""
    files = [file for group in _saved().values() for file in group]
    if not files:
        raise InputError("no saved sessions in the Claude Code, pi or Codex folders on this computer")
    files.sort(key=lambda file: file.stat().st_mtime, reverse=True)
    picked: list[dict[str, str]] = []
    size = 0
    for file in files:
        if len(picked) >= SCAN_SESSIONS:
            break
        length = file.stat().st_size
        if size + length > LOCAL_BYTES:
            continue
        size += length
        picked.append({"name": file.name, "text": file.read_text(encoding="utf-8", errors="replace")})
    if not picked:
        raise InputError("the saved sessions are too large for the page; run: python -m agentguard scan")
    return {**scan(picked), "found": len(files), "checked": len(picked)}


def hook_settings() -> dict[str, Any]:
    agents = [
        {**spec, "id": key, "settings": json.dumps(spec["settings"], indent=2)}
        for key, spec in AGENTS.items()
    ]
    return {"agents": agents}
