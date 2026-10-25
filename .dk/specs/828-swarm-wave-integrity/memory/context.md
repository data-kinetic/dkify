# Feature memory: 828-swarm-wave-integrity

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (red-first tests from the reproductions; full gate per stage), 4 (atomic record and `tasks.md` writes; the merge commit keeps the target's `tasks.md`), 5 (new subcommand, new hook block text, additive `swarm.json` and packet keys: UPGRADING.md and CHANGELOG.md). No principle tags are active in this repository.
- Core: 18,397 of `CORE_LINES` 20,000 on f87126ed; estimate +95 (Stage 1) and +22 (Stage 2). No doctor code (N1), no configuration key, no YAML on hook paths, hook p95 within budget.
- `tasks.md` is read and written only through `tasks.py` (`set_row`, `add_files`, `tick`).

## Important context

- Reproduced 2026-10-25 on f87126ed (research.md R0, `research/repro-787.log`, `research/repro-783.log`): lead edits and commits mid-wave are silent; `swarm amend` does not exist; a lane's own-row edit is dropped at merge; a live wave hands off as stalled with its rows runnable at 0 attempts.
- Already on main (not redone): wave base and lead branch in `swarm.json`; `tasks.md` conflicts no longer fail a lane; `task rebegin`; `read_runs` merges lane logs.
- Stage 1 = #787 + #873 (writers, record, amend, row rule, guard, guidance); Stage 2 = #783 (nudge rail and packet), stacked.
- `dk-swarm.md` has 884 bytes left under the 9 KiB lint cap.

## Open questions

- [ ] Nick: accept the new `swarm amend` subcommand, the plan-gate block for lead edits to a live lane's files, and the own-row merge rule (plan.md, For Nick). Recommended: accept.
- [ ] Nick: verify-result reuse at merge (#873 comment) is a separate feature if wanted.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Contracts: `contracts/` · Tasks: `tasks.md`
- Blockers: `memory/blockers.md`
