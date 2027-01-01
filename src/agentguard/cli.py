"""Command line: check runs, learn a policy, gate a release, diff two traces, open the interface."""

from __future__ import annotations

import argparse
import json
import sys
from itertools import zip_longest
from pathlib import Path
from typing import Any

from . import audit, service
from .policy import Policy, evaluate, learn
from .runs import InputError, Run, load_runs
from .safety import inspect_command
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


def _load(paths: list[str], skip: bool) -> list[Run]:
    if not skip:
        return load_runs(*paths)
    runs: list[Run] = []
    skipped = 0
    for given in paths:
        path = Path(given)
        files = sorted([*path.rglob("*.json"), *path.rglob("*.jsonl")]) if path.is_dir() else [path]
        for file in files:
            try:
                runs += load_runs(file)
            except InputError:
                skipped += 1
    print(f"skipped {skipped} unreadable file(s)", file=sys.stderr)
    if not runs:
        raise InputError("no readable runs")
    return runs


def _read_json(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _write(path: str | None, data: Any) -> None:
    if path:
        Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _check(args: argparse.Namespace) -> int:
    policy = Policy.load(args.policy)
    runs = _load(args.runs, args.skip_unreadable)
    checked = [(run, evaluate(run, policy)) for run in runs]
    flagged = [(run, v) for run, v in checked if v]
    for run, violations in flagged:
        label = f"{run.case}#{run.trial}: " if len(runs) > 1 else ""
        for violation in violations:
            print(f"{label}{violation.message}")
    if len(runs) > 1:
        print(f"{len(flagged)} of {len(runs)} runs flagged")
    elif not flagged:
        print("OK")
    _write(args.json, service.check_runs(runs, policy))
    return 1 if flagged else 0


def _gate(args: argparse.Namespace) -> int:
    options = {
        "cases": _read_json(args.cases) if args.cases else None,
        "policy": _read_json(args.policy) if args.policy else None,
        "alpha": args.alpha,
        "min_drop": args.min_drop,
        "critical": args.critical,
    }
    result = service.gate_runs(
        _load(args.baseline, args.skip_unreadable), _load(args.candidate, args.skip_unreadable), options
    )
    print(f"cases compared: {len(result['cases'])}")
    print(
        f"pass rate: {result['baseline_rate']:.1%} -> {result['candidate_rate']:.1%} "
        f"(p = {result['p_value']:.4f})"
    )
    print(f"tool calls per run: {result['calls_before']:.1f} -> {result['calls_after']:.1f}")
    for title, key in (
        ("worse", "worse"),
        ("better", "better"),
        ("not run", "missing"),
        ("tools never used before", "new_tools"),
    ):
        if result[key]:
            more = f" and {len(result[key]) - 10} more" if len(result[key]) > 10 else ""
            print(f"{title} ({len(result[key])}): {', '.join(result[key][:10])}{more}")
    for reason in result["reasons"]:
        print(f"blocked: {reason}")
    print("GATE: BLOCKED" if result["blocked"] else "GATE: PASS")
    _write(args.json, result)
    return 1 if result["blocked"] else 0


def _scan(args: argparse.Namespace) -> int:
    report = audit.scan(args.paths)
    for found in report["findings"][: args.show]:
        print(f"[{found['severity']}] {Path(found['file']).name} step {found['step']}: {found['message']}")
        print(f"    {found['tool']}: {found['call']}")
    if len(report["findings"]) > args.show:
        print(f"... {len(report['findings']) - args.show} more (use --json for all)")
    print(f"{report['sessions']} sessions, {report['calls']} tool calls, {len(report['findings'])} findings")
    for rule, count in sorted(report["rules"].items(), key=lambda item: -item[1]):
        print(f"  {rule}: {count}")
    if report["unreadable"]:
        print(f"{report['unreadable']} file(s) could not be read and were not checked")
    _write(args.json, report)
    return 1 if report["findings"] else 0


def _inspect(args: argparse.Namespace) -> int:
    found = inspect_command(sys.stdin.read() if args.line == "-" else args.line)
    code = 0 if not found else 2 if any(f.severity == "block" for f in found) else 1
    print(["ok", "ask", "block"][code] + "".join(f"\n  {f.message}" for f in found))
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agentguard")
    sub = parser.add_subparsers(dest="command", required=True)
    skip = argparse.ArgumentParser(add_help=False)
    skip.add_argument("--skip-unreadable", action="store_true", help="skip bad files and say how many")

    p_check = sub.add_parser("check", parents=[skip], help="check runs against a policy")
    p_check.add_argument("runs", nargs="+", help="files or directories, any supported format")
    p_check.add_argument("--policy", required=True)
    p_check.add_argument("--json", help="write a full report")

    p_learn = sub.add_parser("learn", parents=[skip], help="draft a policy from runs you trust")
    p_learn.add_argument("runs", nargs="+")
    p_learn.add_argument("-o", "--output", required=True)

    p_gate = sub.add_parser("gate", parents=[skip], help="block a release if behaviour got worse")
    p_gate.add_argument("--baseline", nargs="+", required=True)
    p_gate.add_argument("--candidate", nargs="+", required=True)
    p_gate.add_argument("--cases", help="case file deciding pass/fail")
    p_gate.add_argument("--policy", help="a violation makes a run fail")
    p_gate.add_argument("--critical", action="append", default=[], help="case that must not get worse")
    p_gate.add_argument("--alpha", type=float, default=0.05)
    p_gate.add_argument("--min-drop", type=float, default=0.02)
    p_gate.add_argument("--json")

    p_diff = sub.add_parser("diff", help="compare two traces step by step")
    p_diff.add_argument("base")
    p_diff.add_argument("new")

    p_serve = sub.add_parser("serve", help="open the interface on this machine")
    p_serve.add_argument("--port", type=int, default=8321)
    p_scan = sub.add_parser("scan", help="audit Claude Code, pi or Codex sessions with built-in rules")
    p_scan.add_argument("paths", nargs="*", help="default: the session folders on this machine")
    p_scan.add_argument("--show", type=int, default=20, help="findings to print")
    p_scan.add_argument("--json", help="write a full report")

    p_hook = sub.add_parser("hook", help="check one call before a coding agent runs it")
    p_hook.add_argument(
        "--agent", choices=sorted(audit.AGENTS), default="claude", help="which agent is calling"
    )
    p_hook.add_argument(
        "--print-settings", action="store_true", help="show the settings to add for that agent"
    )
    p_inspect = sub.add_parser("inspect", help="judge one command: exit 0 fine, 1 ask first, 2 block")
    p_inspect.add_argument("line", help='the command in quotes, or "-" to read it from standard input')
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            return _scan(args)
        if args.command == "hook":
            if args.print_settings:
                print(json.dumps(audit.AGENTS[args.agent]["settings"], indent=2))
                return 0
            answer = audit.hook_answer(sys.stdin.read(), args.agent)
            if answer is not None:
                print(json.dumps(answer))
            return 0
        if args.command == "inspect":
            return _inspect(args)
        if args.command == "check":
            return _check(args)
        if args.command == "gate":
            return _gate(args)
        if args.command == "learn":
            policy = learn(_load(args.runs, args.skip_unreadable))
            _write(args.output, policy.to_dict())
            print(f"allowed {len(policy.allowed_tools or [])} tools; review {args.output} before using it")
            return 0
        if args.command == "serve":
            from .server import make_server

            with make_server(args.port) as server:
                print(f"AgentGuard on http://127.0.0.1:{server.server_address[1]}  (Ctrl+C to stop)")
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return 0
        problems = diff(Trace.load(args.base), Trace.load(args.new))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\n".join(problems) if problems else "OK")
    return 1 if problems else 0
