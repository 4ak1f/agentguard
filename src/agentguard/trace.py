"""Trace capture and offline replay."""

from __future__ import annotations

import functools
import inspect
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SECRET_HINTS = ("password", "secret", "token", "api_key", "authorization")
Tool = Callable[..., Any]


def redact(value: Any) -> Any:
    """Return a JSON-safe copy with values under secret-looking keys removed."""
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]" if any(h in str(k).lower() for h in SECRET_HINTS) else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def _jsonable(value: Any) -> Any:
    """Normalise to what survives a JSON round trip; raises TypeError otherwise."""
    return json.loads(json.dumps(redact(value)))


def _bind(fn: Tool, args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    bound = inspect.signature(fn).bind(*args, **kwargs)
    bound.apply_defaults()
    result: dict[str, Any] = _jsonable(dict(bound.arguments))
    return result


@dataclass
class Call:
    tool: str
    args: dict[str, Any]
    result: Any = None
    error: str | None = None


@dataclass
class Trace:
    calls: list[Call] = field(default_factory=list)
    final_state: dict[str, Any] = field(default_factory=dict)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> Trace:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls([Call(**c) for c in data["calls"]], data.get("final_state", {}))


class Recorder:
    """Wrap real tools and record every call."""

    def __init__(self) -> None:
        self.trace = Trace()

    def tool(self, fn: Tool) -> Tool:
        """Wrap a sync or async tool."""

        def start(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Call:
            call = Call(fn.__name__, _bind(fn, args, kwargs))
            self.trace.calls.append(call)
            return call

        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                call = start(args, kwargs)
                try:
                    result = await fn(*args, **kwargs)
                except Exception as exc:
                    call.error = f"{type(exc).__name__}: {exc}"
                    raise
                call.result = _jsonable(result)
                return result

            return async_wrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            call = start(args, kwargs)
            try:
                result = fn(*args, **kwargs)
            except Exception as exc:
                call.error = f"{type(exc).__name__}: {exc}"
                raise
            call.result = _jsonable(result)
            return result

        return wrapper


class ReplayMismatch(AssertionError):
    """The agent did something the recording did not."""


class ReplayedError(RuntimeError):
    """A tool failed in the recording, so it fails again on replay."""


class Replayer:
    """Answer tool calls from a recording. Real tools are never executed."""

    def __init__(self, recording: Trace) -> None:
        self.recording = recording
        self.trace = Trace()
        self.mismatches: list[str] = []

    def tool(self, fn: Tool) -> Tool:
        """Stand in for a sync or async tool without ever running it."""

        def answer(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            call = Call(fn.__name__, _bind(fn, args, kwargs))
            index = len(self.trace.calls)
            self.trace.calls.append(call)
            expected = self.recording.calls[index] if index < len(self.recording.calls) else None
            if expected is None or (expected.tool, expected.args) != (call.tool, call.args):
                wanted = f"{expected.tool}({expected.args})" if expected else "no further calls"
                message = f"step {index + 1}: expected {wanted}, got {call.tool}({call.args})"
                self.mismatches.append(message)
                raise ReplayMismatch(message)
            call.result, call.error = expected.result, expected.error
            if expected.error:
                raise ReplayedError(expected.error)
            return expected.result

        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                return answer(args, kwargs)

            return async_wrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return answer(args, kwargs)

        return wrapper

    def finish(self) -> None:
        """Fail if any step diverged (even if the agent swallowed it) or was skipped."""
        missing = self.recording.calls[len(self.trace.calls) :]
        problems = self.mismatches + [f"missing call: {c.tool}({c.args})" for c in missing]
        if problems:
            raise ReplayMismatch("; ".join(problems))
