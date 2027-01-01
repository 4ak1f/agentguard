"""Damage real recorded runs at random and require a clean outcome: a result, or InputError.

python scripts/fuzz.py [rounds]
"""

import copy
import json
import random
import sys

from agentguard import service
from agentguard.policy import Policy, evaluate
from agentguard.runs import InputError, parse

JUNK = [
    None,
    True,
    0,
    -1,
    1e308,
    "",
    "x" * 10_000,
    "\u0000\ud800",
    [],
    {},
    [None],
    {"role": "tool"},
    {"role": "assistant", "tool_calls": [None]},
    [[[[]]]],
    {"function": {}},
    "{bad",
]


def spots(node, found):
    if isinstance(node, (dict, list)):
        keys = list(node) if isinstance(node, dict) else range(len(node))
        for key in keys:
            found.append((node, key))
            spots(node[key], found)
    return found


def main(rounds: int) -> None:
    example = service.example("injection")
    seeds = [f["text"] for f in example["files"]]
    seeds.append(
        service.example("gate")["baseline"][0]["text"][:0]
        or json.dumps(
            {"simulations": json.loads(service.example("gate")["baseline"][0]["text"])["simulations"][:3]}
        )
    )
    policy = Policy.from_dict(
        {
            **example["policy"],
            "no_duplicates": ["send_money"],
            "arg_patterns": {"send_money": {"recipient": "[A-Z0-9]+"}},
        }
    )
    rng = random.Random(1)
    accepted = rejected = 0
    for number in range(rounds):
        data = json.loads(rng.choice(seeds))
        for _ in range(rng.randint(1, 6)):
            where = spots(data, [])
            if not where:
                break
            holder, key = rng.choice(where)
            if rng.random() < 0.25:
                del holder[key]
            else:
                holder[key] = copy.deepcopy(rng.choice(JUNK))
        try:
            for run in parse(data):
                evaluate(run, policy)
            accepted += 1
        except InputError:
            rejected += 1
        except Exception:
            print(f"round {number}: {json.dumps(data)[:600]}")
            raise
    print(f"{rounds} damaged inputs: {accepted} read, {rejected} rejected cleanly, 0 crashes")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20_000)
