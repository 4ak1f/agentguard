# Design: AgentGuard 0.2

One tool for the question "is it safe to ship this agent?". ModelSentinel's release gate is merged in.

## Parts
| Module | Job |
|---|---|
| `runs` | One model of a run (tool calls, trusted text, pass label) and importers for real log formats |
| `policy` | Rules over one run, including where argument values came from |
| `guard` | The same rules enforced before a live tool call executes |
| `gate` | Compare two sets of runs over repeated trials and block real regressions |
| `trace` | Record and offline replay (unchanged from 0.1) |
| `server` + `web` | Local interface, standard library only |

## Decisions
- No runtime dependencies. Statistics use `random` with a fixed seed, so a gate gives the same answer twice.
- A gate never passes on unusable input (exit 2).
- Provenance rule: a value passed to a side-effect tool is untrusted if it appeared in a tool result and not
  in the system or user text. It needs no model and is explainable; it cannot see transformed values.
- Release decision: paired one-sided sign-flip permutation test on per-case pass rates, plus a minimum drop,
  plus cases that must never fail. One flaky case is reported, not blocking.
- Policies used for evaluation are written from tool signatures, not from the attack goals.

## Breaker panel (0.4)

The interface is a breaker panel, chosen by the owner from five mockups. Steel page `#d9dde4`, ink `#1c2029`, breaker body `#3c4250`, trip red `#c4201a`, hold amber `#ffb000`. Saira Condensed for display, Saira for text. The cursor is a small switch handle.

- The first screen names the three things to do, numbered because they are done in order: try, scan, protect. Help for files opens where the file is asked for.
- The server reads session folders only on `POST /api/scan-local`, which the localhost Host check and JSON content type keep other sites from calling. It reads the newest 100 files, up to 60 MB, and says how many it left.
- The typed command sits on a busbar with one breaker per kind of rule (`web/src/breakers.json`, checked against the rules by `tests/test_breakers.py`). A blocking rule throws its breaker down, an asking rule holds it halfway. Pressing a breaker types a command that trips it.
- The loop rule has no breaker, because one typed command cannot loop. Loops show up in session audits.
- A session is one wire folded back and forth, with a slanted tick wherever the guard stopped. Without files it shows the measured public sessions as positions only, so no session content ships with the package.
- In "Check runs" each call is a switch on the same busbar, thrown where a rule is broken.
- Handles move with a short spring. The wire draws once. Reduced motion removes both.

## Dark and edge cases (0.6)

- The switch in the header is a small wall switch. It follows the computer's setting until pressed, then remembers. In the dark, breaker bodies and handles are lightened so they still stand out from the wall.
- Agents differ in what a hook may answer. Only Claude Code gets "ask"; Codex, Gemini CLI and Cursor get "deny", because their "ask" is missing or reported unreliable.
- Rules were widened from public reports, then narrowed against 88,149 recorded calls: restoring named files, removing worktrees under `/tmp` and `git branch -D` are left alone.
