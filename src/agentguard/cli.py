"""Command line: check a trace against a policy, or diff two traces."""

from __future__ import annotations

import argparse
import json
import sys
from itertools import zip_longest

from .policy import Policy, check
from .trace import Call, Trace


def _show(call: Call | None) -> str:
    return f"{call.tool}({json.dumps(call.args, sort_keys=True)})" if call else "-"


def diff(base: Trace, new: Trace) -> list[str]:
    lines = [
        f"step {i}: {_show(a)} -> {_show(b)}"
        for i, (a, b) in enumerate(zip_longest(base.calls, new.calls), 1)
        if a is None or b is None or (a.tool, a.args, a.error) != (b.tool, b.args, b.error)
    ]
    if base.final_state != new.final_state:
        lines.append(f"final state: {base.final_state} -> {new.final_state}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentguard")
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check", help="check a trace against a policy")
    p_check.add_argument("trace")
    p_check.add_argument("--policy", required=True)
    p_diff = sub.add_parser("diff", help="compare two traces")
    p_diff.add_argument("base")
    p_diff.add_argument("new")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            problems = check(Trace.load(args.trace), Policy.load(args.policy))
        else:
            problems = diff(Trace.load(args.base), Trace.load(args.new))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\n".join(problems) if problems else "OK")
    return 1 if problems else 0
