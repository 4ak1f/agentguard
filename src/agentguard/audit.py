"""Audit saved sessions with the built-in rules, and answer a coding agent's pre-tool hook."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .runs import InputError, load_runs
from .safety import SECRET_PATTERNS, Finding, LoopDetector, inspect_call
from .sessions import default_folders


def _excerpt(args: dict[str, Any]) -> str:
    text = args.get("command", args.get("cmd")) or args.get("path") or args.get("file_path")
    text = text if isinstance(text, str) else json.dumps(args, default=str)
    for pattern in SECRET_PATTERNS.values():
        text = pattern.sub("[secret]", text)
    return " ".join(text.split())[:160]


def scan(paths: list[str]) -> dict[str, Any]:
    """Every file is one session. Unreadable files are counted, never taken as clean."""
    given = [Path(p) for p in paths] or list(default_folders().values())
    if not given:
        raise InputError("no Claude Code, pi or Codex sessions found; give a file or folder to scan")
    files: list[Path] = []
    for path in given:
        if path.is_dir():
            files += sorted(p for p in path.rglob("*") if p.suffix.lower() in (".json", ".jsonl"))
        elif path.exists():
            files.append(path)
        else:
            raise InputError(f"{path}: not found")
    findings: list[dict[str, Any]] = []
    sessions = calls = unreadable = 0
    for file in files:
        try:
            runs = load_runs(file)
        except InputError:
            unreadable += 1
            continue
        for run in runs:
            sessions += 1
            calls += len(run.steps)
            loop = LoopDetector()
            for number, step in enumerate(run.steps, 1):
                found = inspect_call(step.tool, step.args)
                if loop.record(step.tool, step.args, step.result) and loop.count == loop.limit:
                    found.append(
                        Finding(
                            "loop", "ask", f"{step.tool} gave the same result {loop.limit} times in a row"
                        )
                    )
                findings += [
                    {
                        "file": str(file),
                        "session": run.case,
                        "step": number,
                        "tool": step.tool,
                        "rule": f.rule,
                        "severity": f.severity,
                        "message": f.message,
                        "call": _excerpt(step.args),
                    }
                    for f in found
                ]
    if not sessions:
        raise InputError("nothing readable to scan")
    return {
        "sessions": sessions,
        "calls": calls,
        "unreadable": unreadable,
        "rules": dict(Counter(f["rule"] for f in findings)),
        "findings": findings,
    }


def hook_answer(text: str) -> dict[str, Any] | None:
    """The reply to a Claude Code PreToolUse hook. None leaves the normal permission flow alone."""
    try:
        data = json.loads(text)
        tool, args = data["tool_name"], data["tool_input"]
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise ValueError("unexpected shape")
        found = inspect_call(tool, args)
    except (ValueError, KeyError, TypeError, RecursionError):
        found = [Finding("unreadable", "ask", "could not read this call")]
    if not found:
        return None
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny" if any(f.severity == "block" for f in found) else "ask",
            "permissionDecisionReason": "AgentGuard: " + "; ".join(f.message for f in found),
        }
    }


HOOK_SETTINGS = {
    "hooks": {
        "PreToolUse": [
            {
                "matcher": "Bash|PowerShell|Write|Edit|mcp__.*",
                "hooks": [{"type": "command", "command": "python -m agentguard hook", "onFailure": "block"}],
            }
        ]
    }
}
