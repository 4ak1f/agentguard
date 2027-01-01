# Changelog

## 0.2.0 (2027-01-01)

- Merged ModelSentinel: case files and a release gate that accounts for run-to-run variation.
- Importers for OpenAI and Anthropic messages, AgentDojo, τ-bench and τ²-bench.
- New rules: `no_untrusted_values`, `trusted_tools`, `require_before`, `arg_patterns`.
- `Guard` blocks calls before they run.
- Local web interface with real examples; `learn`, `gate` and `serve` commands.
- Measured on public recorded runs; see docs/RESULTS.md.

## 0.1.0 (2026-12-31)

- Record, replay and policy checks.
