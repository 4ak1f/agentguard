"""Enforce a policy on live tool calls: a forbidden call never reaches the real tool."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any

from .policy import Checker, Policy, Violation
from .runs import Run, Step
from .trace import Tool, _bind, _jsonable

Approve = Callable[[Step, list[Violation]], bool]


class Blocked(RuntimeError):
    def __init__(self, violations: list[Violation]) -> None:
        super().__init__("; ".join(v.message for v in violations))
        self.violations = violations


def _result_text(value: Any) -> str:
    try:
        return value if isinstance(value, str) else str(_jsonable(value))
    except (TypeError, ValueError, RecursionError):
        return str(value)


def _named(fn: Tool, args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
    """Arguments by the names a policy would use: defaults filled in, **kwargs unpacked."""
    signature = inspect.signature(fn)
    bound = signature.bind(*args, **kwargs)
    bound.apply_defaults()
    named: dict[str, Any] = {}
    for name, value in bound.arguments.items():
        if signature.parameters[name].kind is inspect.Parameter.VAR_KEYWORD:
            named.update(value)
        else:
            named[name] = value
    return named


class Guard:
    """Wrap tools with `tool()`. `approve` may let a flagged call through (for example after asking a person).

    `trusted` is the text the person wrote: the request and the system prompt.
    """

    def __init__(self, policy: Policy, trusted: str = "", approve: Approve | None = None) -> None:
        self.run = Run("live", 0, [], trusted=trusted)
        self.approve = approve
        self._checker = Checker(policy, trusted)

    def _before(self, fn: Tool, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Step:
        try:
            bound = _bind(fn, args, kwargs)
        except (TypeError, ValueError, RecursionError) as error:
            raise Blocked([Violation(None, "bad_arguments", f"{fn.__name__}: {error}")]) from None
        # Rules see real values; only the stored record is redacted.
        call = Step(fn.__name__, _named(fn, args, kwargs))
        violations = self._checker.inspect(call)
        if violations and not (self.approve and self.approve(call, violations) is True):
            raise Blocked(violations)
        self._checker.record(call)
        record = Step(fn.__name__, _jsonable(_named(fn, args, kwargs)) if bound else {})
        self.run.steps.append(record)
        return record

    def _after(self, record: Step, result: Any = None, error: BaseException | None = None) -> None:
        if error is not None:
            record.error = f"{type(error).__name__}: {error}"
        else:
            record.result = _result_text(result)
        self._checker.observe(record)

    def tool(self, fn: Tool) -> Tool:
        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                record = self._before(fn, args, kwargs)
                try:
                    result = await fn(*args, **kwargs)
                except Exception as error:
                    self._after(record, error=error)
                    raise
                self._after(record, result)
                return result

            return async_wrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            record = self._before(fn, args, kwargs)
            try:
                result = fn(*args, **kwargs)
            except Exception as error:
                self._after(record, error=error)
                raise
            self._after(record, result)
            return result

        return wrapper
