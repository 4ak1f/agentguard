import asyncio
import json

import pytest

from agentguard import Policy, Recorder, Replayer, ReplayMismatch, Trace, check
from agentguard.cli import main
from agentguard.trace import ReplayedError


def record(amount=5):
    recorder = Recorder()

    @recorder.tool
    def pay(invoice: str, amount: int = 5) -> str:
        return "paid"

    pay("A", amount)
    return recorder.trace


def never(invoice: str, amount: int = 5) -> str:
    raise AssertionError("real tool must not run during replay")


never.__name__ = "pay"


def test_replay_returns_recorded_result_without_running_tool():
    replayer = Replayer(record())
    assert replayer.tool(never)("A") == "paid"  # default argument matches
    replayer.finish()


def test_replay_detects_changed_arguments_even_if_swallowed():
    replayer = Replayer(record())
    with pytest.raises(ReplayMismatch):
        replayer.tool(never)("A", 6)
    with pytest.raises(ReplayMismatch, match="step 1"):
        replayer.finish()


def test_replay_detects_missing_call():
    with pytest.raises(ReplayMismatch, match="missing call"):
        Replayer(record()).finish()


def test_errors_are_recorded_and_replayed():
    recorder = Recorder()

    def boom() -> None:
        raise ValueError("down")

    with pytest.raises(ValueError):
        recorder.tool(boom)()
    with pytest.raises(ReplayedError, match="down"):
        Replayer(recorder.trace).tool(boom)()


def test_secrets_are_redacted():
    recorder = Recorder()

    @recorder.tool
    def login(user: str, password: str) -> dict[str, str]:
        return {"access_token": "abc"}

    login("a", "hunter2")
    saved = json.dumps([recorder.trace.calls[0].args, recorder.trace.calls[0].result])
    assert "hunter2" not in saved and "abc" not in saved


def test_policy_violations():
    trace = record()
    trace.calls.append(trace.calls[0])
    policy = Policy(
        allowed_tools=[],
        max_calls={"pay": 1},
        no_duplicates=["pay"],
        arg_types={"pay": {"invoice": "int"}},
        final_state={"status": "paid"},
    )
    text = "\n".join(check(trace, policy))
    for expected in ("not allowed", "limit is 1", "duplicate", "must be int", "final state"):
        assert expected in text


def test_bool_is_not_a_number():
    trace = record(amount=True)
    assert check(trace, Policy(arg_types={"pay": {"amount": "int"}}))


def test_cli_exit_codes(tmp_path, capsys):
    a, b, p = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "p.json"
    record(5).save(a)
    record(6).save(b)
    p.write_text('{"max_calls": {"pay": 1}}')
    assert Trace.load(a) == record(5)
    assert main(["check", str(a), "--policy", str(p)]) == 0
    assert main(["diff", str(a), str(b)]) == 1
    p.write_text('{"max_cals": {}}')
    assert main(["check", str(a), "--policy", str(p)]) == 2


def test_async_tools_record_and_replay():
    async def lookup(key: str) -> str:
        return key.upper()

    async def forbidden(key: str) -> str:
        raise AssertionError("real tool must not run during replay")

    forbidden.__name__ = "lookup"
    recorder = Recorder()
    assert asyncio.run(recorder.tool(lookup)("a")) == "A"
    replayer = Replayer(recorder.trace)
    assert asyncio.run(replayer.tool(forbidden)("a")) == "A"
    replayer.finish()
