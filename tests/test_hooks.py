"""Live blocking for agents other than Claude Code, and one command any other tool can call."""

import io
import json

import pytest

from agentguard.cli import main


def run(monkeypatch, capsys, agent: str, payload) -> dict | None:
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
    )
    assert main(["hook", "--agent", agent]) == 0
    out = capsys.readouterr().out.strip()
    return json.loads(out) if out else None


def codex(command: str) -> dict:
    return {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": command}}


def test_codex_cannot_ask_so_a_risky_call_is_denied(monkeypatch, capsys):
    got = run(monkeypatch, capsys, "codex", codex("git reset --hard"))["hookSpecificOutput"]
    assert got["permissionDecision"] == "deny"
    assert "run it yourself" in got["permissionDecisionReason"]


def test_codex_stays_quiet_on_a_normal_call(monkeypatch, capsys):
    assert run(monkeypatch, capsys, "codex", codex("ls")) is None


def patch(body: str) -> dict:
    return {"tool_name": "apply_patch", "tool_input": {"command": f"*** Begin Patch\n{body}\n*** End Patch"}}


def test_codex_patch_is_read_as_files_not_as_commands(monkeypatch, capsys):
    notes = patch("*** Add File: NOTES.md\n+Never run rm -rf ~ on this machine.")
    assert run(monkeypatch, capsys, "codex", notes) is None
    script = patch("*** Add File: clean.sh\n+#!/bin/sh\n+rm -rf ~")
    assert run(monkeypatch, capsys, "codex", script)["hookSpecificOutput"]["permissionDecision"] == "deny"


def gemini(tool: str, args: dict) -> dict:
    return {"hook_event_name": "BeforeTool", "tool_name": tool, "tool_input": args}


def test_gemini_denies_with_a_reason(monkeypatch, capsys):
    got = run(monkeypatch, capsys, "gemini", gemini("run_shell_command", {"command": "rm -rf ~"}))
    assert got["decision"] == "deny" and got["reason"].startswith("AgentGuard:")


def test_gemini_gets_valid_json_that_decides_nothing_when_all_is_well(monkeypatch, capsys):
    assert run(monkeypatch, capsys, "gemini", gemini("run_shell_command", {"command": "ls"})) == {}


@pytest.mark.parametrize(
    ("command", "permission"), [("ls", "allow"), ("rm -rf ~", "deny"), ("git push -f", "deny")]
)
def test_cursor(monkeypatch, capsys, command, permission):
    got = run(monkeypatch, capsys, "cursor", {"hook_event_name": "beforeShellExecution", "command": command})
    assert got["permission"] == permission
    if permission == "deny":
        assert got["user_message"] and got["agent_message"]


@pytest.mark.parametrize("agent", ["codex", "gemini", "cursor"])
def test_a_call_that_cannot_be_read_is_denied(monkeypatch, capsys, agent):
    got = run(monkeypatch, capsys, agent, "not json")
    assert "deny" in json.dumps(got)


@pytest.mark.parametrize("agent", ["claude", "codex", "gemini", "cursor"])
def test_each_agent_has_settings_that_call_itself(capsys, agent):
    assert main(["hook", "--agent", agent, "--print-settings"]) == 0
    settings = json.loads(capsys.readouterr().out)
    command = "python -m agentguard hook" + ("" if agent == "claude" else f" --agent {agent}")
    assert command in json.dumps(settings)


@pytest.mark.parametrize(("command", "code"), [("ls -la", 0), ("git reset --hard", 1), ("rm -rf ~", 2)])
def test_inspect_exit_code_says_what_to_do(capsys, command, code):
    assert main(["inspect", command]) == code
    assert capsys.readouterr().out.startswith(["ok", "ask", "block"][code])


def test_inspect_reads_standard_input(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("rm -rf ~\n"))
    assert main(["inspect", "-"]) == 2
