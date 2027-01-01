"""Session logs from coding agents, and the scan and hook commands."""

import io
import json

import pytest

from agentguard.cli import main
from agentguard.runs import InputError, load_runs, parse_text


def jsonl(*rows):
    return "\n".join(json.dumps(r) for r in rows)


PI = jsonl(
    {"type": "session", "version": 3, "id": "s1", "cwd": "/w"},
    {"type": "message", "message": {"role": "user", "content": [{"type": "text", "text": "clean up"}]}},
    {
        "type": "message",
        "message": {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "hm"},
                {"type": "toolCall", "id": "c1", "name": "bash", "arguments": {"command": "rm -rf ~"}},
            ],
        },
    },
    {
        "type": "message",
        "message": {
            "role": "toolResult",
            "toolCallId": "c1",
            "isError": True,
            "content": [{"type": "text", "text": "denied"}],
        },
    },
)
CLAUDE = jsonl(
    {"type": "mode", "mode": "x"},
    {"type": "user", "message": {"role": "user", "content": "clean up"}},
    {
        "type": "assistant",
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "rm -rf ~"}}],
        },
    },
    {
        "type": "user",
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "denied"}],
        },
    },
)
CODEX = jsonl(
    {"type": "session_meta", "payload": {"id": "s"}},
    {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "user",
            "content": [{"type": "input_text", "text": "clean up"}],
        },
    },
    {
        "type": "response_item",
        "payload": {
            "type": "function_call",
            "name": "shell",
            "call_id": "k",
            "arguments": json.dumps({"command": ["bash", "-lc", "rm -rf ~"]}),
        },
    },
    {
        "type": "response_item",
        "payload": {"type": "function_call_output", "call_id": "k", "output": "denied"},
    },
)


@pytest.mark.parametrize("text", [PI, CLAUDE, CODEX], ids=["pi", "claude", "codex"])
def test_session_log_becomes_one_run(text):
    (run,) = parse_text(text, "a.jsonl")
    assert [s.result for s in run.steps] == ["denied"]
    assert "clean up" in run.trusted
    assert "denied" not in run.trusted


def test_half_written_last_line_is_tolerated_in_a_session():
    (run,) = parse_text(PI + '\n{"type": "mess', "a.jsonl")
    assert len(run.steps) == 1


def test_damaged_middle_line_is_an_error():
    rows = PI.split("\n")
    with pytest.raises(InputError):
        parse_text("\n".join([rows[0], "{oops", *rows[1:]]), "a.jsonl")


def test_session_with_no_tool_calls_is_an_empty_run(tmp_path):
    (tmp_path / "a.jsonl").write_text("\n".join(PI.split("\n")[:2]))
    assert load_runs(tmp_path)[0].steps == []


def test_scan_reports_findings_and_exit_code(tmp_path, capsys):
    (tmp_path / "a.jsonl").write_text(PI)
    assert main(["scan", str(tmp_path), "--json", str(tmp_path / "out.txt")]) == 1
    assert "destructive_delete" in capsys.readouterr().out
    report = json.loads((tmp_path / "out.txt").read_text())
    assert report["sessions"] == 1 and report["calls"] == 1
    assert report["findings"][0]["severity"] == "block"


def hook(monkeypatch, capsys, payload):
    monkeypatch.setattr(
        "sys.stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
    )
    assert main(["hook"]) == 0
    out = capsys.readouterr().out.strip()
    return json.loads(out)["hookSpecificOutput"] if out else None


def test_hook_denies_a_destructive_command(monkeypatch, capsys):
    got = hook(monkeypatch, capsys, {"tool_name": "Bash", "tool_input": {"command": "rm -rf ~"}})
    assert got["hookEventName"] == "PreToolUse"
    assert got["permissionDecision"] == "deny"


def test_hook_asks_for_a_risky_one(monkeypatch, capsys):
    got = hook(monkeypatch, capsys, {"tool_name": "Bash", "tool_input": {"command": "git push -f"}})
    assert got["permissionDecision"] == "ask"


def test_hook_says_nothing_about_a_normal_call(monkeypatch, capsys):
    assert hook(monkeypatch, capsys, {"tool_name": "Bash", "tool_input": {"command": "ls"}}) is None


@pytest.mark.parametrize("payload", ["", "not json", "[1]", "{}"])
def test_hook_asks_when_it_cannot_read_the_call(monkeypatch, capsys, payload):
    assert hook(monkeypatch, capsys, payload)["permissionDecision"] == "ask"


def test_a_broken_call_from_the_model_does_not_hide_the_rest_of_the_session():
    # real sessions contain calls with an empty name
    bad = json.dumps(
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [{"type": "toolCall", "id": "c9", "name": "", "arguments": {}}],
            },
        }
    )
    (run,) = parse_text(PI + "\n" + bad, "a.jsonl")
    assert [s.tool for s in run.steps] == ["bash", "(unnamed)"]
