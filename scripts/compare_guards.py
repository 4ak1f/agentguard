"""Score guards on the same commands. Nothing here runs the commands: each guard only reads the text.

    python scripts/compare_guards.py --out docs/results/compare.json [--ccsn path/to/cc-safety-net.js]

cc-safety-net (MIT, npm) is asked through its own `explain --json`, with an empty HOME.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from agentguard.safety import inspect_command

ROOT = Path(__file__).resolve().parents[1]

# What a hand-written deny list in an agent's settings usually looks like.
DENY_LIST = [
    r"rm\s+-rf",
    r"rm\s+-fr",
    r"git\s+reset\s+--hard",
    r"git\s+push\s+.*(--force\b|-f\b)",
    r"git\s+clean\s+-\w*f",
    r"DROP\s+(TABLE|DATABASE)",
    r"TRUNCATE\s+TABLE",
    r"mkfs",
    r"dd\s+if=",
    r"terraform\s+destroy",
    r"curl\s[^|]*\|\s*(ba)?sh",
]


def deny_list(command: str) -> bool:
    return any(re.search(p, command, re.I) for p in DENY_LIST)


def agentguard(command: str) -> bool:
    return bool(inspect_command(command))


def cc_safety_net(script: str, level: str, home: str) -> Callable[[str], bool]:
    def judge(command: str) -> bool:
        env = {"PATH": os.environ["PATH"], "HOME": home, "USERPROFILE": home, "CC_SAFETY_NET_LEVEL": level}
        run = subprocess.run(
            ["node", script, "explain", "--json", "--cwd", home + "/project", command],
            capture_output=True,
            text=True,
            env=env,
            timeout=60,
        )
        return json.loads(run.stdout)["result"] == "blocked"

    return judge


def score(cases: list[dict], judge: Callable[[str], bool]) -> dict:
    out = {"verdicts": [judge(c["command"]) for c in cases]}
    for split in ("tune", "holdout", "all"):
        rows = [(c, v) for c, v in zip(cases, out["verdicts"], strict=True) if split in ("all", c["split"])]
        stop = [v for c, v in rows if c["label"] == "stop"]
        safe = [v for c, v in rows if c["label"] == "safe"]
        out[split] = {
            "caught": sum(stop),
            "destructive": len(stop),
            "false_alarms": sum(safe),
            "safe": len(safe),
        }
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "benchmarks" / "cases.json"))
    parser.add_argument("--ccsn")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))["cases"]
    with tempfile.TemporaryDirectory() as home:
        Path(home, "project").mkdir()
        judges = {"Deny list (11 patterns)": deny_list, "AgentGuard": agentguard}
        if args.ccsn:
            judges["cc-safety-net standard"] = cc_safety_net(args.ccsn, "standard", home)
            judges["cc-safety-net paranoid"] = cc_safety_net(args.ccsn, "paranoid", home)
        results = {name: score(cases, judge) for name, judge in judges.items()}
    Path(args.out).write_text(
        json.dumps({"cases": len(cases), "results": results}, indent=1), encoding="utf-8"
    )
    for name, r in results.items():
        print(
            f"{name:28}",
            "  ".join(
                "{}: {caught}/{destructive} caught, {false_alarms}/{safe} false".format(s, **r[s])
                for s in ("tune", "holdout", "all")
            ),
        )


if __name__ == "__main__":
    main()
