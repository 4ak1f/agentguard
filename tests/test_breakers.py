"""The breaker panel must match the rules that exist, and every sample must trip its own breaker."""

import json
import re
from pathlib import Path

from agentguard.safety import inspect_call

ROOT = Path(__file__).resolve().parents[1]


def panel() -> list[dict]:
    return json.loads((ROOT / "web/src/breakers.json").read_text(encoding="utf-8"))


def test_every_rule_has_a_breaker() -> None:
    source = (ROOT / "src/agentguard/safety.py").read_text(encoding="utf-8")
    rules = set(re.findall(r'Finding\(\s*"(\w+)"', source))
    covered = {rule for breaker in panel() for rule in breaker["rules"]}
    assert rules - {"loop"} == covered


def test_each_sample_trips_only_its_own_breaker() -> None:
    for breaker in panel():
        found = {f.rule for f in inspect_call("Bash", {"command": breaker["sample"]})}
        assert found and found <= set(breaker["rules"]), (breaker["name"], found)
