# Feature memory: 003-plugin-exec-json

Short-lived context for this feature, read at the start of every session that works on it. The changelog (`changelog.md`) is the diary.

## Key constraints

- `.dk/memory/principles.md`; `AGENTS.md` conventions (stdlib only, startup budgets, tests never touch the real `~/.dk`).
- `CORE_LINES` is not raised: the change is net +1 line in `src/dkify/cli.py`.
- No version bump (`AGENTS.md`: only when asked).
- Attribution: author `Dkify by Data Kinetic <dkify@datakinetic.com>`, trailer `Buy the ticket. Take the ride.` + `Co-Authored-By: Dkify <dkify@datakinetic.com>`.

## Important context

- The defect: `cli.main` strips every `--json`, also after `--`, so `dkify plugin exec plane -- <verb> --json` runs the plugin without the flag (dkify 3.7.2 and `main` `d7a6205b`). Found by dk-harnesses' end-to-end test of the plane plugin (its 002 Stage 7, T071; `verification/T071.md` there has the reproduction).
- `plugin exec <name> <verb> --json` without a `--` is left as it is: `/dk-analyze` writes it for jev.
- The number is 003 because feature 002 (`002-plane-plugin-home`) is open as PR #663.

## Open questions

- None.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Blockers: `memory/blockers.md`
