# Robustness

| Check | Result |
|---|---|
| 100,000 damaged copies of real runs (`scripts/fuzz.py`) | 51,405 read, 48,595 rejected with a clear error, 0 crashes |
| All 36,679 AgentDojo files through `agentguard check` | 36,472 runs in 14 s, about 360 MB of memory; 207 empty files reported |
| Live guard replay of 5,074 successful attacks | Stops at the same call as the log check in all 5,074 |
| Browser checks at 1360 and 360 px (`web/ui-stress.mjs`) | 48 of 48 |
| Unit tests | 76 |

The browser script covers bad, empty, binary and deeply nested uploads, HTML inside logs, a 3,000-call run,
long tool names, keyboard use, reduced motion (phone pass) and an axe accessibility scan of both screens.
Automated scans do not find every accessibility problem, and no screen reader user has tried it.

## Found and fixed while testing

- A tool defined with `**kwargs` hid its argument names from the live guard, so rules did not apply.
- A failed prerequisite call still satisfied `require_before`.
- A wrong type deep inside a log crashed the importer instead of reporting bad input.
- `python -m agentguard` did not run.
- The tape reels pushed the page sideways; long tool names did the same on phones.

## Choices that fail closed

Bad input exits 2 and never passes. Unlabelled runs cannot be gated. A baseline case missing from the
candidate blocks. The server answers only to localhost, accepts only JSON posts up to 64 MB and sends a
strict content security policy.
