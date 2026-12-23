# Feature 006-replay-under-six — Stage Status (as of 2026-11-04)

**Branch**: 006-replay-under-six
**Feature dir**: .dk/specs/006-replay-under-six/
**Pipeline state**: in-progress
**Current stage pointer**: Stage 2
**Last updated by**: fixture

## Stage 1 — The digest and the caches ✅

**Entry gate**: the previous stage closed
**Exit gate type**: code-only-safe
**Exit gate**: gates green
**Task range**: T001-T006


## Stage 2 — The window ⏳

**Entry gate**: the previous stage closed
**Exit gate type**: code-only-safe
**Exit gate**: gates green
**Task range**: T007-T012

- ⏸ T011 — dependent-task: needs 10 PRs after the landing — natural reschedule: when the tenth PR after the landing merges

## Replan history

**Next action**: Finish T001, then `/dk-stage close` once T011's window is measured.
