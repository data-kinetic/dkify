# Feature memory: 830-unclosed-stage-signal

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (one rule for close and the signal), 5 (`stage status` exit codes unchanged; additive `unclosed` key and lines). No principle tags active.
- Core: 18,397 of 20,000 on f87126ed; estimate +20. No doctor code, no configuration key. Brief within the 80 ms hook budget: `state.view` only for a candidate.

## Important context

- Reproduced 2026-10-25 (`research/repro-824.log`): no `unclosed` key; the brief has only the feature, Next action and principles lines.
- "Landed" = close's rule (`state.view`), not the checkbox (the fixture's T002 is landed and unticked).
- `stage close --stage N` already closes an earlier stage; no close change.
- `dk-build.md` has 221 bytes of lint room.

## Open questions

- none

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Tasks: `tasks.md`
- Blockers: `memory/blockers.md`
