"""Session logs that coding agents write to disk: Claude Code, pi and Codex."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# where each agent keeps its sessions, relative to the home folder
HOMES = {
    "Claude Code": ".claude/projects",
    "pi": ".pi/agent/sessions",
    "Codex": ".codex/sessions",
}


def default_folders() -> dict[str, Path]:
    return {name: Path.home() / sub for name, sub in HOMES.items() if (Path.home() / sub).is_dir()}


def _is_session(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    kind = row.get("type")
    if kind in ("session", "session_meta", "response_item"):
        return True
    if kind in ("user", "assistant") and isinstance(row.get("message"), dict):
        return True
    return kind in ("mode", "summary", "queue-operation", "file-history-snapshot", "last-prompt")


def read_rows(text: str) -> list[dict[str, Any]] | None:
    """The records of a session log, or None if this is some other JSONL file.

    A session being written right now can end in half a line, so only the last line may be broken.
    """
    lines = [line for line in text.splitlines() if line.strip()]
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(lines):
        try:
            row = json.loads(line)
        except ValueError:
            if number == len(lines) - 1 and rows:
                break
            if rows:
                raise
            return None
        if not rows and not _is_session(row):
            return None
        if isinstance(row, dict):
            rows.append(row)
    return rows or None


def _named(message: dict[str, Any]) -> dict[str, Any]:
    content = message.get("content")
    if not isinstance(content, list):
        return message
    fixed = [
        {**b, "name": "(unnamed)"}
        if isinstance(b, dict) and b.get("type") == "tool_use" and not b.get("name")
        else b
        for b in content
    ]
    return {**message, "content": fixed}


def to_messages(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Turn session records into the chat messages the importer already reads."""
    messages: list[dict[str, Any]] = []
    for row in rows:
        kind = row.get("type")
        message = row.get("message")
        payload = row.get("payload")
        if kind == "message" and isinstance(message, dict):  # pi
            content = message.get("content")
            if message.get("role") == "toolResult":
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": message.get("toolCallId"),
                        "content": content,
                        "error": bool(message.get("isError")),
                    }
                )
            elif message.get("role") == "assistant" and isinstance(content, list):
                calls = [
                    {"id": b.get("id"), "name": b.get("name") or "(unnamed)", "arguments": b.get("arguments")}
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "toolCall"
                ]
                text = [b for b in content if isinstance(b, dict) and b.get("type") == "text"]
                messages.append({"role": "assistant", "content": text, "tool_calls": calls})
            elif message.get("role") == "user":
                messages.append(message)
        elif kind in ("user", "assistant") and isinstance(message, dict):  # Claude Code
            # isMeta rows are text the program added, not something the person typed
            if not row.get("isMeta"):
                messages.append(_named(message))
        elif kind == "response_item" and isinstance(payload, dict):  # Codex
            item = payload.get("type")
            if item == "message":
                messages.append({"role": payload.get("role"), "content": payload.get("content")})
            elif item in ("function_call", "custom_tool_call"):
                call = {
                    "id": payload.get("call_id"),
                    "name": payload.get("name") or "(unnamed)",
                    "arguments": payload.get("arguments", payload.get("input")),
                }
                messages.append({"role": "assistant", "content": None, "tool_calls": [call]})
            elif item in ("function_call_output", "custom_tool_call_output"):
                messages.append(
                    {"role": "tool", "tool_call_id": payload.get("call_id"), "content": payload.get("output")}
                )
    return messages
