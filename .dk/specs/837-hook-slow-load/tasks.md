# Tasks: 837-hook-slow-load

**Issues**: refs data-kinetic/dkify#836, #837 and #842 (they report the symptom; this makes the next report diagnosable. It does not make the hooks faster).

<!--
Planned on 2026-10-26 against origin/main f87126ed (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: the code row on mid with premium as the fallback (it touches the hook wrapper after the handler, off the hot path); tests and the proof on mid; baseline and docs on fast with mid as the fallback.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: …")`. Core lines: estimate +4 on 18,397. Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key.

Gate: `uv run --frozen dkify task verify <T>` through the verify-slot wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count (18,397); that `uv run --frozen pytest tests/unit/test_feedback.py -q` passes; and the stored summary and detail of a forced hook_slow incident on main (use the idiom of `tests/unit/test_feedback.py` around line 64 with `HOOK_BUDGET_MS = -1` in a scratch test copy deleted by exact name, or `python -c`) — `.dk/specs/837-hook-slow-load/research/baseline.md`

## Phase 2 — Red-first tests

- [x] T002 [US1] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, in `tests/unit/test_feedback.py` (next to the existing forced-slow tests): `test_hook_slow_message_and_detail_carry_ms_budget_and_load` (the stored incident's summary matches `took \d+ ms \(budget -1 ms\), 1-minute load \d+\.\d` — use a monkeypatched `os.getloadavg` returning `(3.14, 2.0, 1.0)` so the text is `1-minute load 3.1` — and its `detail` holds `ms`, `budget_ms` and `load1`), `test_hook_slow_without_a_load_average_says_unknown` (`os.getloadavg` raising `OSError`: `load unknown`, no `load1`, incident still recorded), and control `test_hook_slow_fingerprint_is_unchanged` (the fingerprint equals the live `feedback.fingerprint("hook_slow", "hook tag-gate", "", "", "")` (not a hard-coded hex: it includes the version's major.minor); unmarked, passes now). Each reaches its failing point through an assertion. Record the red run in `research/red-first-T002.md` (FR-001–FR-003) — `tests/unit/test_feedback.py`, `.dk/specs/837-hook-slow-load/research/red-first-T002.md`

## Phase 3 — Code

- [x] T003 [US1] [needs:T002] [kind:code] [model:mid] [fallback:premium] Add the numbers (plan.md, Design): in `hooks.py` where `hook_slow` is recorded, read the 1-minute load average (guarded), build the message and add `budget_ms` and `load1` to the data. Remove T002's markers. Record the core count in the commit message (FR-001–FR-004) — `src/dkify/hooks.py`, `tests/unit/test_feedback.py`

## Phase 4 — Docs and proof

- [x] T004 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (a hook_slow report states the measured handler milliseconds, the budget and the 1-minute load average, so a regression can be told from a loaded machine; refs #836, #837, #842); `capabilities.toml` a `[hook-slow-numbers]` row (status green, stage L13) with T002's test ids — `CHANGELOG.md`, `capabilities.toml`
- [ ] T005 [needs:T003,T004] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `test_core_line_budget` and the measured delta; `git diff origin/main -- src/dkify/doctor.py src/dkify/config.py` empty; the contract fixture tests (`incident.v1/v2`) pass; T002's two behaviour tests fail on an extract of f87126ed and pass here — `.dk/specs/837-hook-slow-load/research/local-proof.md`
