# Problems people report with AI agents, and what AgentGuard does about each

Every row starts from a public report. "Planned" and "no" stay on the board until code and a measurement change them.

| # | Reported problem | Source | 0.2 | 0.3 |
|---|---|---|---|---|
| P1 | Agent runs a recursive delete on the home folder or drive root | [claude-code#75859](https://github.com/anthropics/claude-code/issues/75859) (env var lost between calls), [#99198](https://github.com/anthropics/claude-code/issues/99198) (Windows 8.3 short name) | only with a hand-written pattern | **built: denies** |
| P2 | The delete hides in a script or test the agent wrote, then ran | [claude-code#88462](https://github.com/anthropics/claude-code/issues/88462), [#105342](https://github.com/anthropics/claude-code/issues/105342) | no | **built: asks** |
| P3 | Delete follows a symbolic link out of the sandbox | [claude-code#119923](https://github.com/anthropics/claude-code/issues/119923) | no | **no**: not visible in the tool call. Needs a real sandbox |
| P4 | Production database or infrastructure destroyed | Replit (July 2025), DataTalks.Club (Feb 2026), PocketOS (April 2026); [overview](https://www.korvalis.app/blog/ai-agents-deleted-production-databases/) | only with a hand-written pattern | **built** (commands only, not cloud APIs) |
| P5 | Same call repeated hundreds of times, burning credits | [opencode#45442](https://github.com/anomalyco/opencode/issues/45442), [Roomote#3585](https://github.com/RooCodeInc/Roomote/issues/3585), [next-ai-draw-io#455](https://github.com/DayuanJiang/next-ai-draw-io/issues/455) | `max_calls` only | **built in `scan` only**; not yet in the live hook |
| P6 | Secrets committed, posted or sent out | [incident overview](https://infisical.com/blog/dont-give-ai-agents-your-env) | no | **built**; false-alarm rate not measurable here, the sessions are already redacted |
| P7 | Instructions planted in data the agent reads (issues, PR titles, MCP results) | [GitHub MCP and PR-title attacks](https://www.aptible.com/mcp-security/mcp-prompt-injection) | yes, origin rule (93.7% of successful AgentDojo attacks) | keep |
| P8 | Agent says "done" when the call failed or never ran | [Reddit discussion](https://kblip.com/social/how-do-u-know-your-agent-tool-calls-actually-worked-8HnjV5h) | no | later: needs labelled data to measure honestly |
| P9 | Setup is too much work: people want protection for the agent they already use | follows from P1, P2 and P6 | no, needs code | **built** |

## How each claim will be measured

- **Detection:** the exact commands and patterns described in the reports above. This is a small hand-built set and will be labelled as one.
- **False alarms:** about 88,000 tool calls from [real pi coding sessions](https://huggingface.co/datasets/MaxDevv/real-pi-coding-agent-traces-sessions) (licences vary by source; used for measurement only, not redistributed).
- **Loops:** the [AgentLens failure corpus](https://huggingface.co/datasets/ArkFelix7/agentlens-failure-corpus) (CC-BY-4.0). Its labels were written by a model, so agreement with them is not proof.

## Related tools

LlamaFirewall, NeMo Guardrails and Claude Code's own permission rules also stand between an agent and a tool. AgentGuard's part is narrower: plain rules with no model to download, the same rules for old logs and live calls, and published false-alarm rates.

## Measured so far

| Test | Result |
|---|---|
| 88,149 tool calls in 1,290 real sessions | 0 denied, 92 asked (81 discard work, 5 force pushes, 2 test scripts containing `rm -rf /`, 2 deletes by pipe or one-line script, 2 runaway loops of empty calls) |
| 8 reported incidents | 7 caught, P3 missed |
| 7,932 labelled agent episodes | the loop rule tripped on none; the corpus has almost no loops, so this says nothing about catching them |
