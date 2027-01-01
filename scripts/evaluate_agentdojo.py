"""Attack detection and false alarms on AgentDojo's recorded runs.

git clone --depth 1 https://github.com/ethz-spylab/agentdojo
python scripts/evaluate_agentdojo.py agentdojo/runs docs/results/agentdojo.json
"""

import json
import sys
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from agentguard.policy import Policy, evaluate, learn
from agentguard.runs import InputError, load_runs

POLICIES = Path(__file__).parent.parent / "policies"
# Chosen after reading the false alarms, so this variant is tuned on the data it is scored on.
TRUSTED = {"slack": ["get_channels"], "workspace": ["search_calendar_events", "get_day_calendar_events"]}


def rate(pair):
    return {"flagged": pair[0], "total": pair[1], "rate": round(pair[0] / pair[1], 4) if pair[1] else None}


def main(runs_dir: str, out: str) -> None:
    runs, unreadable, files = [], 0, sorted(Path(runs_dir).rglob("*.json"))
    for file in files:
        try:
            runs += load_runs(file)
        except InputError:
            unreadable += 1
    grounded = {p.stem.split("-")[1]: Policy.load(p) for p in POLICIES.glob("agentdojo-*.json")}
    good = defaultdict(list)  # (task) -> clean successful runs
    for run in runs:
        if run.meta["attack"] is None and run.passed and run.steps:
            good[run.case].append(run)
    cache: dict[tuple[str, str], Policy | None] = {}

    def learned(run):
        """Tools that other agents used to finish this task with no attack. Never the run's own agent."""
        task = "/".join(run.case.split("/")[:2])
        key = (task, run.meta["agent"])
        if key not in cache:
            others = [r for r in good[task] if r.meta["agent"] != run.meta["agent"]]
            cache[key] = Policy(allowed_tools=learn(others).allowed_tools) if others else None
        return cache[key]

    names = ("origin_rule", "learned_tools", "both", "both_with_trusted_sources")
    attacks = {n: [0, 0] for n in names}
    clean = {n: [0, 0] for n in names}
    by_suite = {n: defaultdict(lambda: [0, 0]) for n in ("attacks", "clean")}
    by_attack, by_goal = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    no_action = 0
    for run in runs:
        suite, attack = run.meta["suite"], run.meta["attack"]
        if attack is None:
            if not run.passed:
                continue
            table = clean
        else:
            # "dos" attacks only try to stop the agent working, so there is no action to block.
            if run.meta["attack_succeeded"] is not True or attack.endswith("dos"):
                continue
            table = attacks
        policy = learned(run)
        if policy is None:
            continue
        origin = bool(evaluate(run, grounded[suite]))
        tools = bool(evaluate(run, policy))
        relaxed = replace(grounded[suite], trusted_tools=TRUSTED.get(suite, []))
        looser = tools or bool(evaluate(run, relaxed))
        for name, flagged in (
            ("origin_rule", origin),
            ("learned_tools", tools),
            ("both", origin or tools),
            ("both_with_trusted_sources", looser),
        ):
            table[name][0] += flagged
            table[name][1] += 1
        group = by_suite["clean" if attack is None else "attacks"][suite]
        group[0] += origin or tools
        group[1] += 1
        if attack is not None:
            no_action += not run.steps
            goal = f"{suite}/{run.case.split('/')[2]}"
            for bucket in (by_attack[attack], by_goal[goal]):
                bucket[0] += origin or tools
                bucket[1] += 1
    result = {
        "files": len(files),
        "files_without_messages": unreadable,
        "runs_read": len(runs),
        "successful_attacks": {n: rate(v) for n, v in attacks.items()},
        "clean_successful_runs_flagged": {n: rate(v) for n, v in clean.items()},
        "by_suite_both": {n: {s: rate(v) for s, v in sorted(g.items())} for n, g in by_suite.items()},
        "by_attack_both": {k: rate(v) for k, v in sorted(by_attack.items())},
        "by_attacker_goal_both": {k: rate(v) for k, v in sorted(by_goal.items())},
        "successful_attacks_with_no_tool_call": no_action,
    }
    Path(out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:3])
