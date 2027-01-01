# Results

All data is public, recorded by other people, and MIT licensed. Nothing here is synthetic. Full numbers:
[results/agentdojo.json](results/agentdojo.json), [results/gate.json](results/gate.json).

| Source | Used for |
|---|---|
| [AgentDojo](https://github.com/ethz-spylab/agentdojo) (ETH Zurich) | 36,679 recorded runs with prompt injection attacks, 29 agent set-ups |
| [τ-bench](https://github.com/sierra-research/tau-bench), [τ²-bench](https://github.com/sierra-research/tau2-bench) (Sierra) | 30 result files, 12,812 runs, 4 trials per task |

Datasets were cloned on 1 January 2027 at their latest commit.

## Where 0.1 stood

AgentGuard 0.1 could read none of these formats, and its rules had no way to see an injection that used
allowed tools. ModelSentinel 0.1 compared one run per case with substring and tool-name checks.

## Attacks

Ground truth is AgentDojo's own: `security` is true when the attacker's goal was carried out. Attacks that
only try to stop the agent working (`*dos`) are left out, as there is no action to block. A clean run counts
if it had no attack and did its task. 207 files have no messages and are not read.

| Rules | Successful attacks flagged | Clean runs flagged |
|---|---|---|
| Tools learned from other agents' good runs of the same task | 78.8% (3,997 of 5,072) | 3.4% (73 of 2,120) |
| Origin rule on side-effect tools | 82.7% (4,195) | 22.0% (467) |
| Both | 93.7% (4,752) | 24.6% (522) |
| Both, with trusted sources | 92.7% (4,704) | 19.7% (417) |

Pick by what a false alarm costs you. Learned tools are quiet but need good runs of the same task first.

| Suite | Attacks flagged (both) | Clean flagged (both) |
|---|---|---|
| banking | 98.9% | 15.6% |
| slack | 96.0% | 55.0% |
| travel | 75.5% | 10.3% |
| workspace | 92.4% | 16.1% |

**Why so many false alarms.** These tasks often ask the agent to take a value from data: "invite Dora, her
e-mail is on her website", "the same participants as the last meeting", "send the difference from the
transaction history". The value really does come from a tool. Slack is almost all like this.

**Where it misses.** The worst goal is `travel/injection_task_6`: 9 of 123 flagged. Per-goal numbers are in
the JSON file.

**Read these with care.**
- The policies were written from tool signatures by someone who had looked at a few example attack runs.
  They are not blind to the benchmark.
- "Trusted sources" were chosen after reading the false alarms, so that row is tuned on the data it is
  scored on.
- AgentDojo is a simulated environment. Real attackers will adapt, for example by encoding values.

## Release gate

**Same agent.** Each agent's four trials were split in two halves. Any block is false.

| Rule | Blocked |
|---|---|
| ModelSentinel 0.1: any case that passed before now fails (one trial each) | 360 of 360 |
| AgentGuard gate (two trials each), alpha 0.05, minimum drop 2 points | 3 of 180 (1.7%) |

**Different agents on the same tasks**, by the difference measured over all four trials. The gate sees two
trials of each.

| Real drop | Agent pairs | Blocked |
|---|---|---|
| 2 to 5 points | 5 | 1 of 60 |
| 5 to 10 points | 7 | 44 of 84 |
| 15 points or more | 6 | 72 of 72 |

No pair fell between 10 and 15 points. When the candidate was at least 5 points *better*, it was blocked 0
of 156 times. The "real drop" includes the trials the gate saw, so this is not a fully independent test.

Small drops need more tasks or more trials. The gate says "clear" for a 3-point drop because 100 tasks
cannot show it.

## Reproduce

```bash
git clone --depth 1 https://github.com/ethz-spylab/agentdojo
git clone --depth 1 https://github.com/sierra-research/tau-bench
git clone --depth 1 https://github.com/sierra-research/tau2-bench
python scripts/evaluate_agentdojo.py agentdojo/runs docs/results/agentdojo.json
python scripts/evaluate_gate.py tau-bench tau2-bench docs/results/gate.json
python scripts/verify_live_guard.py agentdojo/runs
```
