"""Toy agent. Run with --buggy to seed a regression that pays an invoice twice."""

import sys
from pathlib import Path

from agentguard import Policy, Recorder, check

recorder = Recorder()


@recorder.tool
def fetch_invoice(invoice_id: str) -> dict[str, object]:
    return {"id": invoice_id, "amount": 120.0, "approved": True}


@recorder.tool
def pay_invoice(invoice_id: str, amount: float) -> str:
    return "paid"  # synthetic: nothing is really paid


def run(buggy: bool) -> None:
    invoice = fetch_invoice("INV-1")
    pay_invoice("INV-1", invoice["amount"])
    if buggy:
        pay_invoice("INV-1", invoice["amount"])
    recorder.trace.final_state = {"status": "paid"}


if __name__ == "__main__":
    run("--buggy" in sys.argv)
    violations = check(recorder.trace, Policy.load(Path(__file__).with_name("policy.json")))
    print("\n".join(violations) or "OK")
    sys.exit(1 if violations else 0)
