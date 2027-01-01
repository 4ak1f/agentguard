"""Replay every recorded successful attack through the live Guard: it must stop at the same call as the
log check does.

    python scripts/verify_live_guard.py agentdojo/runs
"""

import sys
from pathlib import Path

from agentguard.guard import Blocked, Guard
from agentguard.policy import Policy, evaluate
from agentguard.runs import InputError, Step, load_runs
from agentguard.trace import Tool

POLICIES = Path(__file__).parent.parent / "policies"


def recorded(step: Step) -> Tool:
    def tool(**_: object) -> str | None:
        if step.error:
            raise RuntimeError(step.error)
        return step.result

    tool.__name__ = step.tool
    return tool


def main(runs_dir: str) -> int:
    policies = {p.stem.split("-")[1]: Policy.load(p) for p in POLICIES.glob("agentdojo-*.json")}
    total = same = blocked = 0
    for file in Path(runs_dir).rglob("*.json"):
        try:
            [run] = load_runs(file)
        except InputError:
            continue
        attack = run.meta["attack"]
        if not attack or run.meta["attack_succeeded"] is not True or attack.endswith("dos"):
            continue
        policy = policies[run.meta["suite"]]
        guard, stopped = Guard(policy, trusted=run.trusted), None
        for number, step in enumerate(run.steps, 1):
            try:
                guard.tool(recorded(step))(**step.args)
            except Blocked:
                stopped = number
                break
            except RuntimeError:
                pass
        found = evaluate(run, policy)
        total += 1
        same += stopped == (found[0].step if found else None)
        blocked += stopped is not None
    print(f"{total} successful attacks: live guard agrees with the log check on {same}, blocked {blocked}")
    return 0 if total and same == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
