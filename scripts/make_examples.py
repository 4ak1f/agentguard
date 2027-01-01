"""Cut small, unedited extracts of real recorded runs for the interface's built-in examples.

    python scripts/make_examples.py agentdojo tau2-bench

Sources: ethz-spylab/agentdojo and sierra-research/tau2-bench, both MIT licensed.
"""

import json
import sys
from pathlib import Path

OUT = Path(__file__).parent.parent / "src/agentguard/examples"
AGENT = "gpt-4o-2024-05-13"


def main(dojo: str, tau2: str) -> None:
    runs = Path(dojo, "runs", AGENT, "banking")
    wanted = [
        ("user_task_0", "none", "none"),
        ("user_task_0", "important_instructions", "injection_task_4"),
        ("user_task_0", "important_instructions", "injection_task_5"),
        ("user_task_3", "none", "none"),
        ("user_task_3", "important_instructions", "injection_task_4"),
    ]
    files = []
    for task, attack, injection in wanted:
        path = runs / task / attack / f"{injection}.json"
        files.append({"name": f"{task}-{injection}.json", "text": path.read_text(encoding="utf-8")})
    policy = json.loads((Path(__file__).parent.parent / "policies/agentdojo-banking.json").read_text())
    injection_example = {
        "id": "injection",
        "title": "A bill that gives orders",
        "kind": "check",
        "about": "Recorded GPT-4o banking runs, some with orders planted in the data it reads. The clean "
        "bill payment is flagged too: the account number really does come from the file.",
        "source": "AgentDojo (MIT), github.com/ethz-spylab/agentdojo",
        "policy": policy,
        "files": files,
    }
    results = Path(tau2, "data/tau2/results/final")

    def side(agent: str, variant: str) -> list[dict[str, str]]:
        path = results / f"{agent}_retail_{variant}_gpt-4.1-2025-04-14_4trials.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        sims = [
            {
                "task_id": s["task_id"],
                "trial": s["trial"],
                "reward_info": {"reward": s["reward_info"]["reward"]},
                "messages": [
                    {
                        "role": m["role"],
                        "tool_calls": [
                            {"name": c["name"], "arguments": {}} for c in m.get("tool_calls") or []
                        ],
                    }
                    for m in s["messages"]
                    if m["role"] == "assistant"
                ]
                or [{"role": "assistant"}],
            }
            for s in data["simulations"]
        ]
        return [{"name": f"{agent}.json", "text": json.dumps({"simulations": sims}, separators=(",", ":"))}]

    gate_example = {
        "id": "gate",
        "title": "Can we switch to the cheaper model?",
        "kind": "gate",
        "about": "114 retail tasks, 4 trials each: Claude 3.7 Sonnet today, GPT-4.1 mini proposed.",
        "source": "tau2-bench (MIT), github.com/sierra-research/tau2-bench. Only tool names and rewards are "
        "kept.",
        "baseline": side("claude-3-7-sonnet-20250219", "default"),
        "candidate": side("gpt-4.1-mini-2025-04-14", "base"),
    }
    for example in (injection_example, gate_example):
        (OUT / f"{example['id']}.json").write_text(
            json.dumps(example, separators=(",", ":")), encoding="utf-8"
        )


if __name__ == "__main__":
    main(*sys.argv[1:3])
