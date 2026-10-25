# Feature memory: 833-uncapped-gate-share

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- Principles that bind it: 2 (red-first tests fail on f87126ed by assertion; existing nested, FIFO and declared-request tests are controls), 5 (`gates list --json` gives a number where it gave `null`; the `dk.gate-budget.v1` protocol shared with dkify 3.0 is unchanged). No principle tags active.
- Core: 18,397 of 20,000 on f87126ed (18,436 with #906); estimate +2. No doctor code, no configuration key; `budget.py`, `doctor.py` and `config.py` are not edited.
- Based on main, not on 829 (#906): no code dependency. Keep the shared files' edits where tasks.md says, so either PR merges first without a conflict.

## Important context

- Philipp, 2026-10-25: "Cap it, own PR". The rule: every gate that declares no `workers` asks for `min(4, ⌈budget/2⌉)`; the preset's test gate too (it changes only on budgets 2-6); a declared `workers` is honoured up to the whole budget (D-20261025-uncapped-gate-share).
- The rule lives in `gates.configured()`; `budget.hold()` is unchanged, so nested gates keep `min(want, reused)` through both reuse paths. An other-home nested test (T003) is skipped until #906's `budget._ancestor` is on the branch.
- `gates list` text ends `<min(request, budget)> of <budget> slots`; its JSON keeps each request in `workers` and gains `budget`.
- Reproduction: `research/repro_uncapped.py` → `research/repro-uncapped.log` (4 of 4 held, the 1-slot gate times out).
- Slots do not bound CPU: a command that reads no worker variable (dk-web-v3's build and e2e) can now run beside another heavy gate. The upgrade guide tells such projects to declare `workers`.
- This repository's own gate keeps the default share (7 → 4 workers on this Mac; 215 s at 7). T007 measures it and raises `timeout_s` only if twice the measurement exceeds 600 s.

## Open questions

- [ ] Philipp: schedule lane gate settings (#846, #832: lanes have no `.dk/config.local.toml`) and load-aware grants (#870) as their own features? Not needed to build this one.
- [ ] Philipp: dk-web-v3 declares `workers` on its build and e2e gates when it moves past dkify 3.7.2.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Research: `research.md`, `research/` · Tasks: `tasks.md`
- Grounding: `.dk/ground/gate-budget.md`
- Blockers: `memory/blockers.md`
