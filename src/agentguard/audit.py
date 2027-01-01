"""Audit saved sessions with the built-in rules, and answer a coding agent's pre-tool hook."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .runs import InputError, load_runs
from .safety import Finding, LoopDetector, inspect_call, redact
from .sessions import default_folders


def _excerpt(args: dict[str, Any]) -> str:
    text = args.get("command", args.get("cmd")) or args.get("path") or args.get("file_path")
    text = text if isinstance(text, str) else json.dumps(args, default=str)
    return " ".join(redact(text, len(text)).split())[:160]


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


def _patched_files(patch: str) -> list[tuple[str, str]]:
    """The files a Codex patch touches, with only the lines it adds."""
    files: list[tuple[str, list[str]]] = []
    for line in patch.split("\n"):
        header = re.match(r"\*\*\* (?:Add|Update) File: (.+)", line)
        if header:
            files.append((header.group(1).strip(), []))
        elif files and line.startswith("+"):
            files[-1][1].append(line[1:])
    return [(path, "\n".join(lines)) for path, lines in files]


def _hook_findings(agent: str, text: str) -> list[Finding]:
    try:
        data = json.loads(text)
        if agent == "cursor":
            tool, args = "Shell", {"command": data["command"]}
        else:
            tool, args = data["tool_name"], data["tool_input"]
        if not isinstance(tool, str) or not isinstance(args, dict):
            raise ValueError("unexpected shape")
        if agent == "cursor" and not isinstance(args["command"], str):
            raise ValueError("unexpected shape")
        if tool == "apply_patch":
            # the patch is file content, so it must not be read as a command
            found = [
                f
                for path, added in _patched_files(str(args.get("command", args.get("input", ""))))
                for f in inspect_call("Write", {"file_path": path, "content": added})
            ]
            return list(dict.fromkeys(found))
        return inspect_call(tool, args)
    except (ValueError, KeyError, TypeError, RecursionError):
        return [Finding("unreadable", "ask", "could not read this call")]


def hook_answer(text: str, agent: str = "claude") -> dict[str, Any] | None:
    """The reply to an agent's pre-tool hook. Where nothing is wrong, the agent's own checks still apply.

    Only Claude Code has a dependable "ask". The others get "deny", with a way for the person to act.
    """
    found = _hook_findings(agent, text)
    if not found:
        # Cursor blocks on a missing reply and Gemini expects JSON; Claude Code and Codex want silence
        return {"cursor": {"permission": "allow"}, "gemini": {}}.get(agent)
    reason = "AgentGuard: " + "; ".join(f.message for f in found)
    if agent != "claude":
        reason += ". It was not run. If you want it, run it yourself in your own terminal."
    if agent == "gemini":
        return {"decision": "deny", "reason": reason}
    if agent == "cursor":
        return {"permission": "deny", "user_message": reason, "agent_message": reason}
    decision = "ask" if agent == "claude" and not any(f.severity == "block" for f in found) else "deny"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": reason,
        }
    }


def _entry(matcher: str, agent: str, **extra: Any) -> dict[str, Any]:
    command = "python -m agentguard hook" + ("" if agent == "claude" else f" --agent {agent}")
    return {"matcher": matcher, "hooks": [{"type": "command", "command": command, **extra}]}


AGENTS: dict[str, dict[str, Any]] = {
    "claude": {
        "name": "Claude Code",
        "file": ".claude/settings.json",
        "settings": {
            "hooks": {
                "PreToolUse": [_entry("Bash|PowerShell|Write|Edit|mcp__.*", "claude", onFailure="block")]
            }
        },
        "after": "Restart Claude Code.",
        "note": "If AgentGuard cannot start, Claude Code will block the commands this covers.",
    },
    "codex": {
        "name": "Codex",
        "file": ".codex/hooks.json",
        "settings": {"hooks": {"PreToolUse": [_entry("Bash|apply_patch|mcp__.*", "codex")]}},
        "after": "Start Codex, type /hooks and trust the new hook. Codex skips it until you do.",
        "note": "Codex cannot ask you, so risky commands are refused. "
        "If AgentGuard cannot start, Codex carries on without it.",
    },
    "gemini": {
        "name": "Gemini CLI",
        "file": ".gemini/settings.json",
        "settings": {
            "hooks": {"BeforeTool": [_entry("run_shell_command|write_file|replace|mcp_.*", "gemini")]}
        },
        "after": "Restart Gemini CLI.",
        "note": "Risky commands are refused, not asked about.",
    },
    "cursor": {
        "name": "Cursor",
        "file": ".cursor/hooks.json",
        "settings": {
            "version": 1,
            "hooks": {
                "beforeShellExecution": [
                    {"command": "python -m agentguard hook --agent cursor", "failClosed": True}
                ]
            },
        },
        "after": "Restart Cursor.",
        "note": "Shell commands only. Risky ones are refused, not asked about.",
    },
}
HOOK_SETTINGS = AGENTS["claude"]["settings"]
