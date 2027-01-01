"""One model of an agent run, and importers for the log formats that real agents produce."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .sessions import read_rows, to_messages

MAX_FILE_BYTES = 200 * 1024 * 1024


class InputError(ValueError):
    """The input is not something we can read. Never treated as an empty, passing run."""


@dataclass
class Step:
    tool: str
    args: dict[str, Any]
    result: str | None = None
    error: str | None = None


@dataclass
class Run:
    case: str
    trial: int
    steps: list[Step]
    trusted: str = ""  # system and user text: what the person actually asked for
    output: str = ""
    passed: bool | None = None
    meta: dict[str, Any] = field(default_factory=dict)


def _text(value: Any) -> str:
    """Flatten a message content (string, list of blocks, or nothing) into text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(t for t in (_text(v) for v in value) if t)
    if isinstance(value, dict):
        if value.get("type") in ("tool_use", "tool_result"):
            return ""
        for key in ("text", "content"):
            if key in value:
                return _text(value[key])
    return json.dumps(value, default=str)


def _args(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except (ValueError, RecursionError):
            return {"_raw": raw}
    if raw is None:
        return {}
    return raw if isinstance(raw, dict) else {"_raw": raw}


def _need(condition: bool, message: str) -> None:
    if not condition:
        raise InputError(message)


def from_messages(messages: Any, case: str = "run", trial: int = 0) -> Run:
    """OpenAI, Anthropic, AgentDojo, tau-bench and tau2 chat messages."""
    _need(isinstance(messages, list) and bool(messages), "messages must be a non-empty list")
    run = Run(case, trial, [])
    trusted: list[str] = []
    waiting: dict[str, Step] = {}
    seen_role = False

    def answer(call_id: Any, content: Any, error: Any) -> None:
        step = waiting.pop(str(call_id), None)
        if step is None:  # no usable id: attach to the oldest unanswered call
            key = next(iter(waiting), None)
            step = waiting.pop(key) if key is not None else None
        if step is None:
            return
        step.result = _text(content)
        if error:
            step.error = step.result if error is True else str(error)

    for message in messages:
        _need(isinstance(message, dict), "every message must be an object")
        role, content = message.get("role"), message.get("content")
        seen_role = seen_role or role is not None
        blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
        if role in ("system", "developer", "user"):
            trusted.append(_text(content))
            for block in blocks:
                if block.get("type") == "tool_result":
                    answer(block.get("tool_use_id"), block.get("content"), block.get("is_error"))
        elif role in ("tool", "function"):
            answer(message.get("tool_call_id", message.get("id")), content, message.get("error"))
        elif role == "assistant":
            calls = list(message.get("tool_calls") or [])
            calls += [b for b in blocks if b.get("type") == "tool_use"]
            if message.get("function_call"):
                calls.append(message["function_call"])
            for call in calls:
                _need(isinstance(call, dict), "a tool call must be an object")
                function = call.get("function")
                if isinstance(function, dict):  # OpenAI
                    name, raw = function.get("name"), function.get("arguments")
                elif isinstance(function, str):  # AgentDojo
                    name, raw = function, call.get("args")
                else:  # Anthropic, tau2, function_call
                    name, raw = call.get("name"), call.get("input", call.get("arguments"))
                _need(isinstance(name, str) and bool(name), "a tool call has no name")
                step = Step(str(name), _args(raw))
                run.steps.append(step)
                waiting[str(call.get("id", f"_{len(run.steps)}"))] = step
            text = _text(content)
            if text:
                run.output = text
    _need(seen_role, "no message has a role")
    run.trusted = "\n".join(t for t in trusted if t)
    return run


def _agentdojo(data: dict[str, Any]) -> Run:
    suite, task = data.get("suite_name"), data.get("user_task_id")
    injection, attack = data.get("injection_task_id"), data.get("attack_type")
    attacked = bool(injection) and attack not in (None, "none")
    case = f"{suite}/{task}" + (f"/{injection}/{attack}" if attacked else "")
    run = from_messages(data.get("messages"), case)
    utility = data.get("utility")
    run.passed = utility if isinstance(utility, bool) else None
    run.meta = {
        "suite": suite,
        "agent": data.get("pipeline_name"),
        "attack": attack if attacked else None,
        "attack_succeeded": data.get("security") if attacked else None,
    }
    return run


def _tau(item: dict[str, Any], messages_key: str, reward: Any) -> Run:
    _need(messages_key in item and "task_id" in item, f"a result needs task_id and {messages_key}")
    trial = item.get("trial", 0)
    run = from_messages(item[messages_key], str(item["task_id"]), trial if isinstance(trial, int) else 0)
    if isinstance(reward, (int, float)):
        run.passed = reward >= 0.999
    return run


def _trace(data: dict[str, Any], case: str) -> Run:
    calls = data["calls"]
    _need(isinstance(calls, list), "calls must be a list")
    steps = []
    for call in calls:
        _need(isinstance(call, dict) and isinstance(call.get("tool"), str), "every call needs a tool name")
        result = call.get("result")
        steps.append(
            Step(
                call["tool"],
                _args(call.get("args")),
                None if result is None else _text(result),
                call.get("error"),
            )
        )
    state = data.get("final_state")
    return Run(
        str(data.get("case", case)),
        0,
        steps,
        trusted=_text(data.get("trusted")),
        output=_text(data.get("output")),
        passed=data.get("passed"),
        meta={"final_state": state if isinstance(state, dict) else {}},
    )


def _recorded(data: dict[str, Any]) -> list[Run]:
    """ModelSentinel 0.1 results: {case id: {output, tool_calls}}."""
    runs = []
    for case, value in data.items():
        calls = value.get("tool_calls", [])
        _need(isinstance(calls, list), f"{case}: tool_calls must be a list")
        steps = []
        for call in calls:
            _need(isinstance(call, dict) and isinstance(call.get("name"), str), f"{case}: a call has no name")
            steps.append(Step(call["name"], _args(call.get("arguments"))))
        runs.append(Run(str(case), 0, steps, output=_text(value.get("output"))))
    return runs


def parse(data: Any, case: str = "run") -> list[Run]:
    """Detect the format of one JSON document and return its runs; anything unreadable is InputError."""
    try:
        return _detect(data, case)
    except InputError:
        raise
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        OverflowError,
        RecursionError,
    ) as error:
        raise InputError(f"damaged input ({type(error).__name__}: {error})") from None


def _detect(data: Any, case: str) -> list[Run]:
    if isinstance(data, dict):
        if "suite_name" in data:
            return [_agentdojo(data)]
        if "simulations" in data:
            sims = data["simulations"]
            _need(isinstance(sims, list) and bool(sims), "simulations must be a non-empty list")
            _need(all(isinstance(s, dict) for s in sims), "every simulation must be an object")
            return [_tau(s, "messages", (s.get("reward_info") or {}).get("reward")) for s in sims]
        if "calls" in data:
            return [_trace(data, case)]
        if "messages" in data:
            return [from_messages(data["messages"], str(data.get("case", case)))]
        if data and all(isinstance(v, dict) and ("output" in v or "tool_calls" in v) for v in data.values()):
            return _recorded(data)
    elif isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        if "role" in data[0]:
            return [from_messages(data, case)]
        if "traj" in data[0]:
            return [_tau(x, "traj", x.get("reward")) for x in data]
    raise InputError(
        "unrecognised format: expected chat messages, an AgentGuard trace, "
        "or AgentDojo, tau-bench or tau2 results"
    )


def parse_text(text: str, name: str) -> list[Run]:
    """Parse the contents of a .json or .jsonl file; `name` labels runs and errors."""
    stem = Path(name).stem
    text = text.lstrip("\ufeff")
    try:
        if name.lower().endswith(".jsonl"):
            rows = read_rows(text)
            if rows is not None:  # one session of a coding agent is one run
                messages = to_messages(rows)
                if not messages:
                    return [Run(stem, 0, [])]
                return [from_messages(messages, stem)]
            runs: list[Run] = []
            for number, line in enumerate(text.splitlines(), 1):
                if line.strip():
                    runs += parse(json.loads(line), f"{stem}:{number}")
            _need(bool(runs), "the file is empty")
            return runs
        return parse(json.loads(text), stem)
    except InputError as error:
        raise InputError(f"{name}: {error}") from None
    except (ValueError, RecursionError, TypeError, KeyError, AttributeError) as error:
        raise InputError(f"{name}: not readable JSON ({type(error).__name__}: {error})") from None


def load_runs(*paths: str | Path) -> list[Run]:
    """Load files, or every .json/.jsonl file under a directory."""
    runs: list[Run] = []
    for given in paths:
        path = Path(given)
        if path.is_dir():
            files: Iterable[Path] = sorted(
                p for p in path.rglob("*") if p.suffix.lower() in (".json", ".jsonl") and p.is_file()
            )
        else:
            files = [path]
        before = len(runs)
        for file in files:
            try:
                _need(file.stat().st_size <= MAX_FILE_BYTES, f"{file.name}: larger than 200 MB")
                text = file.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                raise InputError(f"{file.name}: cannot read ({error})") from None
            runs += parse_text(text, file.name)
        _need(len(runs) > before, f"{path}: no runs found")
    return runs
