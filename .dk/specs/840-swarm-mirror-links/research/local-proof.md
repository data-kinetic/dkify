# T004: local proof (2026-10-27)

Head: `cf56b7ca` (T001 to T003 landed). Merge base with `origin/main`: `aac4d8c5`.

## Full gate

The full-gate result is the verify of this row (T004), which the lead queues. It was not run here.

## Core line budget

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`): 7 passed.
- `src/dkify` non-blank Python lines on this head: 18551. On aac4d8c5: 18542 (counted again from an extract, same figure as T001).
- Delta against the merge base: +9 (plan estimate +8). Cap 20,000; headroom 1,449.
- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_swarm_units.py`: 16 passed.

## Reproduction (plan.md, with the real `swarm.mirror`)

Script (outside the repository): `/Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify-rs/840-proof/repro.py`. It builds, under a temporary directory, a lane
`.dk/runs/20261027T100000-abc123/T001/` with `env/bin/python -> python3.14`, a dangling `dangling -> gone` and
`logs/a.log`; a lane `.dk/runs/scratch-fixture/`; a lead whose `env/bin/python3.14` links to an outside file and whose
`logs` links to an outside directory. It calls `swarm.mirror` and prints the five facts. It prints which `dkify` it
imported.

### This head (`uv run --frozen python repro.py` in the worktree)

```
dkify from: .../.claude/worktrees/840-swarm-mirror-links/src/dkify
1 python is link: True python3.14
2 dangling kept as link: True gone
3 outside file now: the user's interpreter
4 outside dir now: []
5 scratch copied: False
lead logs entry is link: False
```

Links kept as links (1, 2), the outside file byte-identical (3), the outside directory empty (4), scratch not copied (5);
the lead's `logs` link was replaced by the lane's directory, not written through.

### aac4d8c5 (`git archive aac4d8c5 | tar -x` into `/Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify-rs/840-proof/extract`, run with `PYTHONPATH=<extract>/src`)

```
dkify from: /Users/pschloz/.local/share/dk-chief-of-staff/scratch/dkify-rs/840-proof/extract/src/dkify
1 python is link: False
2 dangling kept as link: False
3 outside file now: interp
4 outside dir now: ['a.log']
5 scratch copied: True
lead logs entry is link: True
```

All five faults on main: the link became a regular file, the dangling link was dropped, the outside file took the lane's
bytes, the outside directory received the lane's log, and the scratch directory was copied.
