# Feature memory: 823-operator-signals

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (red-first, with planted overdue, future, done and unreadable items), 5 (`stage status` keeps its exit codes and fields; doctor gains a warning: UPGRADING.md). No principle tags are active in this repository (`check.require_tags = false`, so its own AGENTS block does not change).
- `dkify check`'s tags leg is not touched (#758 triage; `tests/unit/test_check.py`). `check.py` is also changed by #806 and #747.
- `stage status`: no `emit.warn` for the signals; the JSON result stays the last stdout line (`tests/unit/test_stage_contract.py`, the plane plugin's reads).
- Core budget: `CORE_LINES = 15350`, 0 free on 1ea45a55. T002 (payback, ≥30) lands before T004/T006 (+26 est.). Payback pool: `stage.py`, `tags.py`, `context.py`, then `harness.py`, `watch.py`, `feedback.py` only (821 owns `doctor.py`, `scaffold.py`, `render.py`, `usage.py`, `gitsrc.py`, `marketplace.py`).
- `dk-build.md` has 298 bytes free under the 9 KiB lint.

## Important context

- Reproduced on 2026-10-21 (research.md R0): status is silent about an overdue re-check and a stale build plan; a row outside every stage range is invisible to status and to every stage close; a fresh project's AGENTS block calls zero tags normal, doctor is silent, check fails; all-inactive tags render an empty table.
- Due grammar: `- [ ] Due <ISO time> — <what>` in `verification/<TID>.md` (contracts/operator-signals.md §1). Stale plan = an id `build-plan.md` does not name (ranges count); time does not work because every verify commits a tick.
- 821 also adds a finding in `doctor.run`: expect a small rebase.

## Open questions

- [ ] Nick: the due-line grammar, and doctor's new warning exiting 1 (plan.md, For Nick). Recommended: accept both.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Contracts: `contracts/` · Tasks: `tasks.md`
