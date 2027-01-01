# How AgentGuard compares

Three guards read the same 110 commands. Nothing was run: each guard only saw the text.
46 of the 64 destructive commands cite a public bug report; the other destructive ones and the 46 harmless
look-alikes are common forms written for this test. All of them are in
[benchmarks/cases.json](../benchmarks/cases.json), and every verdict is in
[results/compare.json](results/compare.json).

| Guard | Destructive commands caught (of 64) | Harmless commands stopped (of 46) |
|---|---:|---:|
| Deny list of 11 patterns | 8 | 7 |
| cc-safety-net 2.15.0, standard | 31 | 3 |
| cc-safety-net 2.15.0, paranoid | 36 | 9 |
| AgentGuard 0.6.0 | 63 | 0 |

**Read the last row with care.** I wrote these cases and then changed AgentGuard's rules to pass them. The
other two never had that chance. The fairer numbers are the ones from before the rules had seen a case:

| AgentGuard | Caught | Harmless stopped |
|---|---:|---:|
| 0.5.0, all 64 | 12 | 0 |
| After fixing one half: the other half, unseen by the rules (of 30) | 19 | 0 |
| cc-safety-net standard, same 30 | 16 | 2 |
| cc-safety-net paranoid, same 30 | 19 | 7 |

So on commands it had not been fitted to, AgentGuard was about level with cc-safety-net: as many catches as
paranoid mode, with fewer false alarms. Even that half is not fully independent, because one person wrote both.

## By kind of damage (final versions)

| Destructive commands | Deny list | AgentGuard | cc-safety-net standard | cc-safety-net paranoid |
|---|---:|---:|---:|---:|
| Deleting files | 3 of 19 | 19 of 19 | 10 of 19 | 14 of 19 |
| Git and GitHub | 3 of 18 | 17 of 18 | 15 of 18 | 15 of 18 |
| Databases, containers, cloud | 1 of 21 | 21 of 21 | 1 of 21 | 2 of 21 |
| Disks, downloads, encoded code | 1 of 6 | 6 of 6 | 5 of 6 | 5 of 6 |

cc-safety-net was run as it installs. It publishes optional rule packs for AWS, Terraform, gcloud and Azure
([its documentation](https://ccsafetynet.com/docs/configuration/rulebooks)); they were not installed or run
here, and its AWS and Terraform packs would be expected to raise the third row.

## Where each one is stronger

- **cc-safety-net** stops `git branch -D`. AgentGuard lets it through on purpose: agents delete merged branches
  often, and git prints the hash to restore one. It also guards secret files and supports more agents, and has
  a settings dashboard and rule packs. None of that is measured here.
- **AgentGuard** covers database, container and cloud commands without extra packs, reads scripts the agent
  writes, audits sessions you already have, and was quieter on build-folder cleanup such as
  `find . -name "*.pyc" -delete`.
- **A deny list** costs nothing and is better than nothing, but matches words: it stopped a commit message that
  only mentioned `git reset --hard`.

## On real work

88,149 tool calls from 1,290 public coding sessions: none denied, 92 sent to a person (about 1 in 1,000).
The first version of the new rules asked 235 times, mostly because agents restore a few files they have just
edited, remove scratch worktrees and delete merged branches. Those are now left alone. The price: a single
named file with changes you wanted can be restored without a question.

## Reproduce

```bash
npm install cc-safety-net@2.15.0
python scripts/compare_guards.py --ccsn node_modules/cc-safety-net/dist/bin/cc-safety-net.js --out compare.json
```

Other guards exist and were not run.
