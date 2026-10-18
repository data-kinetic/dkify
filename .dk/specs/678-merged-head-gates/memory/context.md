# Feature memory: 678-merged-head-gates

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles: plan before code, verify before done, small changes, say what you could not do, leave the tree clean (`.dk/memory/principles.md`). No principle tags are active in this repo.
- AGENTS.md conventions:
  - stdlib only;
  - `emit` for every state change;
  - task attempts only through `runlog.record_attempt()`, adding fields and never renaming;
  - writes are atomic or one `append_line`;
  - children through `proc.run()`, git excepted;
  - exit codes: 0, 1, 2, 3, 4, and 128+n.
- Core line budget: `CORE_LINES = 13500`, with `src/dkify` at 13,399 at `f6212585`. PR #712 (674) claims about 61 lines. This feature costs about 45 lines for the check and about 40 for `feature update`, which is held. Never raise the budget here.
- Decisions D025–D026 are this feature's. D015–D024 belong to the other open lanes: 674, 675, 676 and 677.

## Important context

- The #666 mechanism to reuse is `swarm.full_gates()` (`src/dkify/swarm.py:681-711`), plus `swarm.unverified()` and `not_verified()` (`swarm.py:713-725`). Its surfaces:
  - `tasks_cli._tasks` (`tasks_cli.py:111-120`);
  - `stage.cmd_close` (`stage.py:309-314`);
  - the dashboard board (`report.py:807-818`, `dashboard.html:195`);
  - `swarm prepare` (`swarm.py:439-442`).
- The rule (D025):
  - the current base is `merge-base HEAD <default>`;
  - a covering run's head lies on `{base} ∪ rev-list --ancestry-path base..HEAD`;
  - the newest decisive covering run decides;
  - no covering run while the feature has runs means NOT VERIFIED.

  Proven on the 11 scenarios in `research.md` R2.
- The records:
  - `.dk/runs/full-gates.jsonl`, which `gates run` (clean tree, every gate) and `swarm merge` append to;
  - plus `tasks.jsonl` attempts that are `done` with no `lane_gates`.
- PR preparation in 3.8.1 is `/dk-build` step 6 and `dkify report log --md`. `dkify check` is not a surface, because CI has no `.dk/runs`.
- `dkify feature update` is fully specified (`contracts/cli.md`) and held for the owner's core-line ruling (D026).

## Open questions

- [ ] The owner's core line ruling for `dkify feature update` (about 40 lines), and for the check itself if it lands after #712. Philipp or Nick decides; held row T013.
- [ ] Confirm the flag needs no opt-out key (spec Assumptions). Philipp or Nick.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Research: `research.md` · Contracts: `contracts/cli.md` · Data model: `data-model.md`
- Blockers: `memory/blockers.md`
