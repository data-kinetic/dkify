# Feature memory: 826-operator-signals

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (red-first, with planted overdue, future, done and unreadable items), 5 (`stage status` keeps its exit codes and fields; doctor gains a warning: UPGRADING.md). No principle tags are active in this repository (`check.require_tags = false`, so its own AGENTS block does not change).
- `dkify check`'s tags leg is not touched (#758 triage; `tests/unit/test_check.py`). `check.py` is also changed by #806 and #747.
- `stage status`: no `emit.warn` for the signals; the JSON result stays the last stdout line (`tests/unit/test_stage_contract.py`, the plane plugin's reads).
- Core budget: `CORE_LINES` = 18,350, 26 free on 427a8b4e (18,324 used). Net about +28, funded per N2 (the base carries the shared trim PR); no payback row. Two stages: S1 = #757, S2 = #758.
- `dk-build.md` has 298 bytes free under the 9 KiB lint.

## Important context

- Reproduced on 2026-10-21 (research.md R0): status is silent about an overdue re-check and a stale build plan; a row outside every stage range is invisible to status and to every stage close; a fresh project's AGENTS block calls zero tags normal, doctor is silent, check fails; all-inactive tags render an empty table.
- Due grammar: `- [ ] Due <ISO time> — <what>` in `verification/<TID>.md` (contracts/operator-signals.md §1). Stale plan = an id `build-plan.md` does not name (ranges count); time does not work because every verify commits a tick.
- 824 also adds doctor codes (`_collect`, `Finding`'s code set): land 824 first and rebase. #828 made doctor findings typed; this feature's code is `doctor.tags-unenforced`.

## Open questions

- [ ] Nick: N1, how a guided upgrade treats doctor codes newer than its controller. Blocks S2 (T006).
- [ ] Nick: the due-line grammar, and doctor's new warning exiting 1 (plan.md, For Nick). Recommended: accept both.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Contracts: `contracts/` · Tasks: `tasks.md`
