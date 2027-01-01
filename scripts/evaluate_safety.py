"""Measure the built-in rules: reported incidents, real coding sessions, labelled agent episodes.

python scripts/evaluate_safety.py --pi DIR --agentlens traces.parquet --out docs/results/safety.json

DIR holds the *.jsonl files of huggingface.co/datasets/MaxDevv/real-pi-coding-agent-traces-sessions.
The parquet file is huggingface.co/datasets/ArkFelix7/agentlens-failure-corpus (needs pyarrow).
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from agentguard import audit, service
from agentguard.runs import InputError, load_runs
from agentguard.safety import LoopDetector, inspect_command


def pi_sessions(report: dict) -> dict:
    severity = Counter(f["severity"] for f in report["findings"])
    return {
        "sessions": report["sessions"],
        "tool_calls": report["calls"],
        "unreadable_files": report["unreadable"],
        "findings": len(report["findings"]),
        "would_deny": severity["block"],
        "would_ask": severity["ask"],
        "by_rule": report["rules"],
    }


def positions(folder: str, report: dict) -> dict:
    """Where each finding sits when all sessions are laid end to end. Numbers only, no session content."""
    offset, start = 0, {}
    for file in sorted(Path(folder).rglob("*.jsonl")):
        try:
            runs = load_runs(file)
        except InputError:
            continue
        start[str(file)] = offset
        offset += sum(len(run.steps) for run in runs)
    marks = sorted([start[f["file"]] + f["step"] - 1, f["rule"]] for f in report["findings"])
    return {"calls": offset, "sessions": report["sessions"], "marks": marks}


def agentlens(path: str) -> dict:
    import pyarrow.parquet as pq

    tripped: Counter = Counter()
    total: Counter = Counter()
    for row in pq.read_table(path).to_pylist():
        loop, hit = LoopDetector(), False
        for turn in json.loads(row["turns"] or "[]"):
            results = turn.get("tool_results") or []
            results = json.loads(results) if isinstance(results, str) else results
            answers = {r.get("tool_use_id"): r.get("content") for r in results}
            for block in turn.get("assistant") or []:
                if block.get("type") == "tool_use":
                    hit |= loop.record(block["name"], block.get("input"), answers.get(block.get("id")))
        total[row["outcome"]] += 1
        tripped[row["outcome"]] += hit
    return {"episodes": dict(total), "loop_rule_tripped": dict(tripped)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pi", required=True)
    parser.add_argument("--agentlens", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--reel", help="also write the positions drawn by the interface")
    args = parser.parse_args()
    # Rebuilt from what each public report describes. The rules were written with these in view,
    # so this shows coverage of known cases and is not a detection rate on unseen ones.
    caught = {f"claude-code#{i['issue']}": bool(inspect_command(i["command"])) for i in service.incidents()}
    report = audit.scan([args.pi])
    if args.reel:
        Path(args.reel).write_text(json.dumps(positions(args.pi, report)) + "\n", encoding="utf-8")
    result = {
        "incidents": {"caught": sum(caught.values()), "of": len(caught), "cases": caught},
        "real_sessions": pi_sessions(report),
        "labelled_episodes": agentlens(args.agentlens),
    }
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
