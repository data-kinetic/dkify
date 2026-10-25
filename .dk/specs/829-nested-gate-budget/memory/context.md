# Feature memory: 829-nested-gate-budget

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (reproduction as the red test; existing nested and stale-pid tests as controls), 3 (portable: `/proc` on Linux, one `ps` elsewhere, fail safe without it), 5 (`dk.gate-budget.v1` file protocol shared with dkify 3.0 stays unchanged). No principle tags active.
- Core: 18,397 of 20,000 on f87126ed; estimate +24. No doctor code, no configuration key.

## Important context

- The 3.8.1 incident was #730 (same budget directory), fixed by b6835a05 (18 Oct, released in v3.9.0). What still fails on main: a holder whose slots are in another `DKIFY_HOME` (`research/repro-785.log`), and a timeout log that says nothing about the budget.
- The ancestor test is on the pid already exported (`DK_GATE_SLOT_PID`), never on any live pid.

## Open questions

- [ ] Nick (optional): uncapped gates and lane gate concurrency (#870, #846, #832) stay separate.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Tasks: `tasks.md`
- Blockers: `memory/blockers.md`
