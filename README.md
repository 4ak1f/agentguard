# AgentGuard

**Status:** complete (v0.1.0)

Catch the day your AI agent starts doing something different, such as paying an invoice twice.

AgentGuard records an agent's tool calls, replays them offline and checks them against a policy. It has no
runtime dependencies and needs no model or API key.

## Install

```bash
git clone https://github.com/4ak1f/agentguard && cd agentguard
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Demo

```bash
python examples/invoice_agent.py           # OK
python examples/invoice_agent.py --buggy   # reports the double payment, exit code 1
```

## Record and replay

```python
from agentguard import Recorder, Replayer, Trace

recorder = Recorder()
search = recorder.tool(real_search)
my_agent(search)
recorder.trace.save("scenario.json")

replayer = Replayer(Trace.load("scenario.json"))
my_agent(replayer.tool(real_search))   # real_search is not executed
replayer.finish()                      # raises ReplayMismatch if behaviour changed
```

## Command line

```bash
agentguard check scenario.json --policy policy.json   # 0 pass, 1 violation, 2 bad input
agentguard diff baseline.json candidate.json          # 0 same, 1 different
```

Policy keys: `allowed_tools`, `max_calls`, `no_duplicates`, `arg_types`, `final_state`.
See [examples/policy.json](examples/policy.json).

## How it works

```mermaid
flowchart LR
    A[Agent] --> R[Recorder] --> T[(trace.json)]
    T --> P[Replayer: recorded answers only]
    T --> C[Policy check] --> CI[Exit code for CI]
```

## Limitations

- Sync and async tools are supported; generators and streaming results are not.
- Replay expects calls in the recorded order, so concurrent calls must start in a stable order.
- Arguments and results must be JSON-serialisable.
- Redaction only looks at key names (`password`, `token` and similar). Review traces before committing them.
- Model calls are captured only if you wrap them as tools.

## Development

```bash
ruff check . && mypy && pytest
```
