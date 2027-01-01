"""What a newcomer needs on first open: find their sessions, copy the hook, see a sample file."""

import json
from pathlib import Path

import pytest

from agentguard import service
from agentguard.runs import parse_text

ROOT = Path(__file__).resolve().parents[1]


def session(home: Path, folder: str, name: str, command: str) -> Path:
    path = home / folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"type": "session", "id": name},
        {
            "type": "message",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "toolCall", "id": "1", "name": "bash", "arguments": {"command": command}}
                ],
            },
        },
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_local_reports_what_it_found(home) -> None:
    assert service.local()["found"] == []
    session(home, ".pi/agent/sessions/app", "a.jsonl", "ls")
    assert service.local()["found"] == [{"agent": "pi", "sessions": 1}]


def test_scan_local_judges_sessions_without_any_upload(home) -> None:
    session(home, ".pi/agent/sessions/app", "a.jsonl", "ls")
    session(home, ".claude/projects/app", "b.jsonl", "rm -rf ~")
    got = service.scan_local()
    assert got["totals"]["sessions"] == 2 and got["totals"]["deny"] == 1
    assert got["found"] == 2 and got["checked"] == 2


def test_scan_local_takes_newest_and_says_how_many_it_left(home, monkeypatch) -> None:
    import os

    monkeypatch.setattr(service, "SCAN_SESSIONS", 1)
    old = session(home, ".pi/agent/sessions/app", "old.jsonl", "ls")
    os.utime(old, (1, 1))
    session(home, ".pi/agent/sessions/app", "new.jsonl", "rm -rf ~")
    got = service.scan_local()
    assert (got["found"], got["checked"], got["totals"]["deny"]) == (2, 1, 1)


def test_scan_local_with_nothing_saved_says_so(home) -> None:
    with pytest.raises(ValueError, match="no saved sessions"):
        service.scan_local()


def test_hook_settings_are_valid_json_for_claude_code() -> None:
    agents = {a["id"]: a for a in service.hook_settings()["agents"]}
    assert "PreToolUse" in json.loads(agents["claude"]["settings"])["hooks"]
    assert set(agents) == {"claude", "codex", "gemini", "cursor"}


def samples() -> dict:
    return json.loads((ROOT / "web/src/samples.json").read_text(encoding="utf-8"))


def test_the_check_sample_loads() -> None:
    (run,) = parse_text(samples()["check"]["text"], samples()["check"]["file"])
    assert run.steps


def test_the_gate_sample_loads_with_labels() -> None:
    runs = parse_text(samples()["gate"]["text"], samples()["gate"]["file"])
    assert len(runs) >= 2 and all(run.passed is not None for run in runs)
