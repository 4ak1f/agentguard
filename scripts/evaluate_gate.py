"""False blocks and detection of the release gate on real repeated-trial results.

    git clone --depth 1 https://github.com/sierra-research/tau-bench
    git clone --depth 1 https://github.com/sierra-research/tau2-bench
    python scripts/evaluate_gate.py tau-bench tau2-bench docs/results/gate.json

A/A: one agent against itself (different trials). Any block is a false alarm.
A/B: two agents on the same tasks. The "true" difference is measured on all four trials;
the gate only sees two trials of each.
"""

import json
import sys
from itertools import combinations, permutations
from pathlib import Path

from agentguard.gate import compare
from agentguard.runs import load_runs

HALVES = [((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2))]
BUCKETS = [(0.0, 0.02), (0.02, 0.05), (0.05, 0.10), (0.10, 0.15), (0.15, 1.01)]


def trials(runs, wanted):
    return [r for r in runs if r.trial in wanted]


def naive(before, after):
    """ModelSentinel 0.1: block if any case that passed before now fails (one run each)."""
    passed = {r.case for r in before if r.passed}
    return any(r.case in passed and not r.passed for r in after)


def main(tau: str, tau2: str, out: str) -> None:
    files = {}
    for path in sorted(Path(tau, "historical_trajectories").glob("*.json")):
        agent, domain = path.stem.rsplit("-", 1)
        files[("tau-bench", domain, "default", agent)] = load_runs(path)
    for path in sorted(Path(tau2, "data/tau2/results/final").glob("*_4trials.json")):
        agent, domain, variant = path.stem.split("_")[:3]
        files[("tau2-bench", domain, variant, agent)] = load_runs(path)

    naive_blocks = naive_total = gate_blocks = gate_total = 0
    per_file = []
    for key, runs in files.items():
        got = [naive(trials(runs, {a}), trials(runs, {b})) for a, b in permutations(range(4), 2)]
        naive_blocks += sum(got)
        naive_total += len(got)
        blocked = 0
        for first, second in HALVES:
            for a, b in ((first, second), (second, first)):
                blocked += compare(trials(runs, a), trials(runs, b)).blocked
        gate_blocks += blocked
        gate_total += 6
        per_file.append(
            {
                "run": "/".join(key),
                "cases": len({r.case for r in runs}),
                "pass_rate": round(sum(r.passed for r in runs) / len(runs), 4),
                "gate_false_blocks_of_6": blocked,
            }
        )

    buckets = {b: [0, 0, 0] for b in BUCKETS}  # comparisons, blocked, pairs
    wrong_way = [0, 0]
    pairs = []
    for one, two in combinations(files, 2):
        if one[:3] != two[:3]:
            continue
        rate = {k: sum(r.passed for r in files[k]) / len(files[k]) for k in (one, two)}
        base, cand = sorted((one, two), key=lambda k: -rate[k])
        drop = rate[base] - rate[cand]
        blocked = improved = 0
        for first, second in HALVES:
            for a in (first, second):
                for b in (first, second):
                    blocked += compare(trials(files[base], a), trials(files[cand], b)).blocked
                    improved += compare(trials(files[cand], a), trials(files[base], b)).blocked
        bucket = next(b for b in BUCKETS if b[0] <= drop < b[1])
        buckets[bucket][0] += 12
        buckets[bucket][1] += blocked
        buckets[bucket][2] += 1
        if drop >= 0.05:
            wrong_way[0] += improved
            wrong_way[1] += 12
        pairs.append(
            {
                "baseline": "/".join(base),
                "candidate": "/".join(cand),
                "true_drop": round(drop, 4),
                "blocked_of_12": blocked,
            }
        )
    result = {
        "result_files": len(files),
        "runs": sum(len(r) for r in files.values()),
        "same_agent": {
            "old_any_new_failure_rule": {"blocked": naive_blocks, "total": naive_total},
            "statistical_gate": {"blocked": gate_blocks, "total": gate_total},
        },
        "different_agents_by_true_drop": [
            {"from": lo, "to": min(hi, 1.0), "pairs": p, "blocked": k, "total": n}
            for (lo, hi), (n, k, p) in buckets.items()
            if n
        ],
        "blocked_an_improvement_of_5_points_or_more": {"blocked": wrong_way[0], "total": wrong_way[1]},
        "per_file": per_file,
        "pairs": pairs,
    }
    Path(out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("per_file", "pairs")}, indent=1))
    print([p for p in per_file if p["gate_false_blocks_of_6"]])


if __name__ == "__main__":
    main(*sys.argv[1:4])
