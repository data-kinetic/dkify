# Tasks: NNN-name

<!--
One row per task. `dkify tasks`, `dkify graph …` and `dkify stage …` read this grammar:

  - [ ] [⏸|⛔]? T012 [P] [US2] [needs:T004,T007] [kind:code] [model:mid] [fallback:premium] [intent:change] Description — `path/a.py`, `tests/`

- `[ ]` pending, `[x]` done. The checkbox decides; ⏳/✅ glyphs are decoration.
- ⏸ deferred / ⛔ blocked rows are HELD: never dispatched, never satisfy a dependency.
  Say why in parentheses right after the id: `⏸ T019 (deferred — operator-sign-off: …)`.
- Ids are T + digits, zero-padded (T001). T033a is an error and the row is skipped.
- Markers are read only outside backticks, so a description may quote `[needs:T001]`.
- Declared files come only from the clause after the LAST ` — ` followed by a backtick.
  A trailing `/` means "any file beneath". Two rows touching the same file never share a wave.
- `## Phase N — Label` orders the waves: every task depends on every task of the previous
  non-empty phase. `[P]` is informational; parallelism comes from the graph.
-->

## Phase 1 — Setup

- [ ] T001 Set up the package skeleton — `pyproject.toml`, `src/app/__init__.py`
- [ ] T002 [P] Add lint and test configuration — `ruff.toml`

## Phase 2 — Foundation

- [ ] T003 [kind:code] [model:mid] Add the config loader — `src/app/config.py`
- [ ] T004 [P] Write tests for the config loader — `tests/test_config.py`
- [ ] T005 [needs:T003] [fallback:premium] Add the token store; the loader's `[needs:…]` text here is not a marker — `src/app/tokens.py`

## Phase 3 — User story 1: refresh a session

- [ ] T010 [US1] [needs:T005] Add the refresh endpoint — `src/app/refresh.py`, `tests/test_refresh.py`
- [ ] T011 [US1] [intent:verify] Verify refresh against the staging API
- [ ] T012 [US1] [docs] Document the refresh flow — `docs/refresh.md`
- [ ] ⏸ T019 (deferred — operator-sign-off: production token scope) [US1] Rotate production tokens — `ops/rotate.sh`
- [ ] ⛔ T020 (blocked — hardware-block: HSM not delivered) [US1] Sign tokens with the HSM — `src/app/hsm/`
