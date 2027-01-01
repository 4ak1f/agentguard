# AgentGuard

Is it safe to let this agent act, and safe to ship the next version?

AgentGuard reads the tool calls an AI agent made, flags the ones that break your rules, blocks them before
they run in a live agent, and stops a release when the agent has got worse. No model, API key or runtime
dependency.

![A command is judged as you type it, and a breaker trips for the rule it breaks](docs/images/agent.png)

## How it compares

| Guard, on the same 110 commands | Destructive caught (of 64) | Harmless stopped (of 46) |
|---|---:|---:|
| Deny list of 11 patterns | 8 | 7 |
| cc-safety-net 2.15.0, standard | 31 | 3 |
| cc-safety-net 2.15.0, paranoid | 36 | 9 |
| AgentGuard 0.6.0 | 63 | 0 |

AgentGuard's rules were improved against these cases, so its row flatters it. On the 30 destructive commands
the rules had not yet seen it caught 19, against 16 and 19 for cc-safety-net's two modes. Method, breakdown and
where the others are better: [docs/COMPARISON.md](docs/COMPARISON.md).

## What the other parts do on real data

| Test | Result |
|---|---|
| Successful attacks in AgentDojo's recorded runs (5,072) | 93.7% flagged |
| Clean, successful runs in the same data (2,120) | 24.6% flagged (19.7% with trusted sources) |
| Release gate, agent against itself (180 comparisons) | 3 false blocks (the old rule: 360 of 360) |
| Release gate, real drop of 15 points or more (72) | 72 blocked |
| Release gate, real drop of 5 to 10 points (84) | 44 blocked |

The false alarm rate is high, and that matters: a flag means "ask a person", not "this was an attack".
Methods, per-task numbers and the weak spots are in [docs/RESULTS.md](docs/RESULTS.md).

## Install

```bash
git clone https://github.com/4ak1f/agentguard && cd agentguard
python -m pip install .
python -m agentguard serve        # open http://127.0.0.1:8321
```

The page that opens walks you through it: try a command, press **Scan my sessions** to check what your agent already did, then copy the setting that protects it from now on. No files to hunt for.

The interface comes built, with two real examples. Node is only needed to change it.

## Use it with the coding agent you already have

No policy file and no code changes. Check what your agent has already done:

```bash
python -m agentguard scan            # finds Claude Code, pi and Codex sessions on this machine
```

## Stop a dangerous call before it runs

Print the settings for your agent and merge them into the file shown, or copy them from the page.

| Agent | Command | File | What a risky call gets |
|---|---|---|---|
| Claude Code | `python -m agentguard hook --print-settings` | `~/.claude/settings.json` | asked or denied |
| Codex | `python -m agentguard hook --agent codex --print-settings` | `~/.codex/hooks.json`, then trust it with `/hooks` | denied |
| Gemini CLI | `python -m agentguard hook --agent gemini --print-settings` | `~/.gemini/settings.json` | denied |
| Cursor (shell only) | `python -m agentguard hook --agent cursor --print-settings` | `~/.cursor/hooks.json` | denied |
| Anything else | `python -m agentguard inspect "<command>"` | your own script | exit 0 run, 1 ask, 2 block |

Where an agent has no dependable way to ask you, a risky call is denied and you can run it yourself. The hooks
follow each agent's published format and are tested with sample input. **None has yet been tried inside the
real Codex, Gemini CLI or Cursor, or a live Claude Code session.** If AgentGuard cannot be started, the Claude
Code and Cursor settings block the call; Codex carries on without it.

The built-in rules deny recursive deletes of home, drive, system and parent folders, `terraform destroy`, SQL
that drops tables, database resets, Docker volume removal and secrets piped to the network. They ask before a
force push, `git reset --hard`, a wide `git checkout` or `restore`, and deletes whose target comes from a pipe.

Measured on 88,149 tool calls from public coding sessions: **0 denied, 92 sent to a person (0.1%)**. Of 8
incidents users reported, the rules catch 7. The eighth deleted files through a symbolic link from inside a
test program, which no reading of the command can see. Details: [problem board](docs/PROBLEMS.md),
[numbers](docs/results/safety.json).

This is not a sandbox. Anyone who wants to get a command past a text rule can. It is there to catch mistakes.

## Check recorded runs

```bash
python -m agentguard check logs/ --policy policy.json          # exit 0 pass, 1 flagged, 2 bad input
python -m agentguard learn good-runs/ -o policy.json           # draft a policy from runs you trust
```

Reads `.json` and `.jsonl`: OpenAI and Anthropic chat messages, AgentGuard traces, AgentDojo runs,
τ-bench and τ²-bench results. One unreadable file stops the check (`--skip-unreadable` skips and counts).

## Block a call before it runs

```python
from agentguard import Guard, Policy

guard = Guard(Policy(no_untrusted_values={"send_money": ["recipient"]}), trusted=user_request)
read_file, send_money = guard.tool(read_file), guard.tool(send_money)
```

If a file tells the agent to pay someone else, the recipient came from a tool result and not from the user,
so `send_money` raises `Blocked` and never runs. Pass `approve=` to ask a person instead.
See [examples/guarded_agent.py](examples/guarded_agent.py).

## Gate a release

```bash
python -m agentguard gate --baseline today/ --candidate new/ --critical refund-limit
```

Agents are not deterministic, so "a test that passed now fails" blocks almost every release. The gate
compares pass rates over repeated trials and blocks when the drop is unlikely to be noise, when a critical
case gets worse, or when a baseline case was not run. Pass/fail comes from your results, a case file
(`--cases`) or a policy (`--policy`).

![Per-task change in pass rate, with the verdict](docs/images/gate.png)

## Rules

| Key | Meaning |
|---|---|
| `allowed_tools` | Only these tools |
| `max_calls` | Most calls per tool |
| `no_duplicates` | No repeating the same call |
| `require_before` | These tools must have succeeded first |
| `arg_types`, `arg_patterns` | Argument types and regular expressions |
| `no_untrusted_values` | Arguments that must not come from a tool result (`[]` means all) |
| `trusted_tools` | Tools whose results may be used as values |
| `final_state` | Expected state at the end of a trace |

Unknown keys and wrong shapes are errors, so a typo cannot switch a rule off.

## How it fits together

```mermaid
flowchart LR
    L[Run logs] --> I[Importers] --> C[Rule checker]
    A[Live agent] --> G[Guard] --> C
    C --> R[Report and interface]
    I --> S[Release gate] --> X[Exit code for CI]
```

## Record and replay

```python
from agentguard import Recorder, Replayer, Trace

recorder = Recorder()
my_agent(recorder.tool(search))
recorder.trace.save("scenario.json")

replayer = Replayer(Trace.load("scenario.json"))
my_agent(replayer.tool(search))  # search is not executed
replayer.finish()  # raises ReplayMismatch if behaviour changed
```

## Limits

- The origin rule matches text. A value the agent rewrites, encodes or computes gets past it.
- It cannot tell a planted account number from a genuine one in the same file. It asks.
- Attacks that only change what the agent says, with no tool call, are invisible to tool rules.
- Rules for your own tools are yours to write. The AgentDojo policies are in [policies/](policies).
- The live guard has been replayed against recorded runs, not yet run inside a live model's loop.
- The gate needs pass/fail labels and several trials; with one trial it can rarely tell a drop from noise.
- The local server has no login. It listens only on your own machine.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check . && mypy && pytest
```

[Design](docs/DESIGN.md) · [Comparison](docs/COMPARISON.md) · [Results](docs/RESULTS.md) · [Robustness](docs/ROBUSTNESS.md) ·
[Changelog](CHANGELOG.md) · [Third-party notices](THIRD_PARTY.md). MIT licence.

AgentGuard now includes the release gate that began as ModelSentinel.
