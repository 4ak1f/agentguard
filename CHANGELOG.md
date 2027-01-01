# Changelog

## 0.6.0 (2027-01-02)

- Live blocking for Codex, Gemini CLI and Cursor as well as Claude Code, and `agentguard inspect` for anything else.
- Many more commands are recognised, taken from public bug reports: Docker volumes, Prisma, Drizzle and Supabase resets, S3, Redis, MongoDB, `rsync --delete`, `find -delete`, `xargs rm`, discards with git, and commands hidden behind `wsl` or `ssh`.
- A dark switch.
- [A comparison](docs/COMPARISON.md) with another guard and a deny list, on the same commands.
- On 88,149 real calls the guard now asks 92 times (0.5.0: 42).

## 0.5.0 (2027-01-02)

- The first screen says what AgentGuard is and what to do, in three steps.
- One button scans the Claude Code, pi and Codex sessions saved on your computer.
- Shows where session files live, the hook setting to copy, and downloadable sample files.

## 0.4.0 (2027-01-02)

- New look: a breaker panel. Each kind of rule is a switch that trips on the command you type; press one to try it.
- Sessions are drawn as a wire with a tick at each stop, and recorded runs as a row of switches.

## 0.3.0 (2027-01-01)

- Built-in safety rules that need no policy file: destructive shell, PowerShell and cmd commands, destructive scripts the agent writes, secrets in arguments, loops.
- `agentguard scan` audits Claude Code, pi and Codex sessions.
- `agentguard hook` stops or asks before a call runs in Claude Code.
- New first view in the interface: try a command, and see a reel of your own sessions.
- A session with a call that has no name is read instead of rejected.
- Problem board linking each rule to the reports behind it, with measurements on 88,149 real tool calls.

## 0.2.0 (2027-01-01)

- Merged ModelSentinel: case files and a release gate that accounts for run-to-run variation.
- Importers for OpenAI and Anthropic messages, AgentDojo, τ-bench and τ²-bench.
- New rules: `no_untrusted_values`, `trusted_tools`, `require_before`, `arg_patterns`.
- `Guard` blocks calls before they run.
- Local web interface with real examples; `learn`, `gate` and `serve` commands.
- Measured on public recorded runs; see docs/RESULTS.md.

## 0.1.0 (2026-12-31)

- Record, replay and policy checks.
