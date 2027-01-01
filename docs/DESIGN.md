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

## Your agent view (0.3)

The first view has two objects. The head is a strip of tape across the page where any command can be typed; the verdict stamps under it with no animation on typing. The reel winds every call of a session into one spiral, and a mark sticks out wherever the guard stopped. Without files it shows the measured public sessions as positions only, so no session content ships with the package. The reel draws itself once when it loads and stays still after that; reduced motion removes the draw.
