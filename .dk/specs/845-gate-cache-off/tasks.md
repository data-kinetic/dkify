# Tasks: 845-gate-cache-off

**Issues**: refs data-kinetic/dkify#877 (part 1 only; part 2, verify proving declared tests ran, is spec 846, so #877 stays open) and #834 (closed duplicate).

<!--
Planned on 2026-10-27 against origin/main aac4d8c5 (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. The baseline and its reproduction are recorded with the red-first tests (T001), so the stage pays one gate run less. Lanes: tests and code on mid with premium as the fallback; docs on fast; the proof on mid.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T002: …")`. Core lines: estimate +4 on 18,542 (+3 for turbo and nx; +1 for Go's test cache, rows T005 and T006 added on 27 Oct after T003 landed). Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key. The code row touches only `gate_env` (spec 833 and PR #906 change other functions of `gates.py`).

Gate: `uv run --frozen dkify task verify <T>` through the solo-run wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Red-first tests

- [x] T001 [US1] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, in `tests/unit/test_gates.py` after `test_gate_env_and_full_log`, with a helper that puts a fake `turbo` and `nx` script on PATH (prints `FULL TURBO`, exit 0, unless `TURBO_FORCE` / `NX_SKIP_NX_CACHE` is `true`, then prints a failure, exit 1): `test_a_turbo_gate_does_not_pass_on_a_cache_replay` and `test_an_nx_gate_does_not_pass_on_a_cache_replay` (outcome `fail`, exit 1), `test_an_inherited_cache_setting_is_overridden` (`TURBO_FORCE=false` in the environment: still `fail`), and control `test_a_gate_can_turn_its_own_cache_back_on` (`TURBO_FORCE=false turbo run test` passes; unmarked, passes now). Each failing case reaches its failing point through an assertion. Fold the baseline into the row's note `research/red-first-T001.md`: `src/dkify` non-blank Python lines (18,542), that `tests/unit/test_gates.py` passes on main, and the red run (the three marked tests fail on main by assertion, the control passes) (FR-001, FR-002) — `tests/unit/test_gates.py`, `.dk/specs/845-gate-cache-off/research/red-first-T001.md`

## Phase 2 — Code

- [x] T002 [US1] [needs:T001] [kind:code] [model:mid] [fallback:premium] Turn the caches off (plan.md, Design; D-20261027-gate-caches-off, D-20261027-gate-caches-override): add `CACHE_OFF` next to `SCRUBBED_ENV` and `env.update(CACHE_OFF)` in `gates.gate_env`, nothing else in `gates.py`. Remove T001's markers. Record the core count in the commit message (FR-001, FR-002, FR-004) — `src/dkify/gates.py`, `tests/unit/test_gates.py`

## Phase 3 — Docs

- [x] T003 [needs:T002] [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (gates run with `TURBO_FORCE=true` and `NX_SKIP_NX_CACHE=true`, so a cache replay cannot pass a gate; a gate that wants its cache sets the variable to `false` in its `run`; refs #877, #834); a sentence in the `[gates]` comment of `src/dkify/share/config.defaults.toml` saying the same; `capabilities.toml` a `[gate-caches-off]` row (status green, stage L13) with T001's test ids (FR-003) — `CHANGELOG.md`, `capabilities.toml`, `src/dkify/share/config.defaults.toml`

## Phase 4 — Go's test cache (added 2026-10-27 after T003 landed)

- [ ] T005 [US1] [needs:T002] [kind:test] [model:mid] [fallback:premium] Write the Go tests, red first, in `tests/unit/test_gates.py` after `test_a_gate_can_turn_its_own_cache_back_on` (plan.md, Design, "Go's test cache"), in the shape of `_fake_cache_tool`: a fake `go` on PATH that prints `ok  probe (cached)`, exit 0, unless `GOFLAGS` holds `-count=1` as an entry, then prints a failure, exit 1, with any inherited `GOFLAGS` deleted. `test_a_go_gate_does_not_pass_on_a_cached_test_result` (`go test ./...`: outcome `fail`, exit 1); `test_a_projects_own_goflags_are_kept` (`gate_env` with `GOFLAGS=-mod=vendor` in its base gives `-mod=vendor -count=1`); `test_a_real_go_test_is_not_replayed_from_its_cache` (skipped unless `go` is on PATH: a one-test module in `tmp_path`, `GOCACHE` and `GOPATH` under `tmp_path`, `GOTOOLCHAIN=local`, warmed by one plain `go test ./...`; then the gate `go test ./...` passes and its output has no `(cached)`); each xfail strict until T006, red by assertion. Control `test_a_go_gate_can_turn_its_own_test_cache_back_on` (`GOFLAGS= go test ./...` passes; unmarked, passes now). Run the file once with go 1.27.3 first on PATH (`~/.local/share/dk-chief-of-staff/tools/go1.27.3/bin`) so the real-go case is shown red, not skipped. Record the red run in `research/red-first-T005.md` (FR-005, SC-004) — `tests/unit/test_gates.py`, `.dk/specs/845-gate-cache-off/research/red-first-T005.md`
- [ ] T006 [US1] [needs:T003,T005] [kind:code] [model:mid] [fallback:premium] Turn Go's test cache off (plan.md, Design, "Go's test cache"; D-20261027-go-test-cache-off): in `gates.gate_env`, right after `env.update(CACHE_OFF)`, append `-count=1` to `GOFLAGS`, keeping the entries already there; nothing else in `gates.py`. Remove T005's markers. Extend T003's records to Go: the `CHANGELOG.md` bullet, the `[gates]` comment in `src/dkify/share/config.defaults.toml` (a gate turns Go's cache back on with `GOFLAGS=` in its `run`), and the `[gate-caches-off]` row of `capabilities.toml` (T005's test ids; notes). Record the core count in the commit message (FR-003, FR-005) — `src/dkify/gates.py`, `tests/unit/test_gates.py`, `CHANGELOG.md`, `capabilities.toml`, `src/dkify/share/config.defaults.toml`

## Phase 5 — Proof

- [ ] T004 [needs:T002,T003,T006] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the solo-run wrapper with go 1.27.3 first on PATH (the row's own verify is that run); `test_core_line_budget` and the measured delta; `git diff origin/main -- src/dkify/doctor.py src/dkify/config.py` empty; T001's three behaviour tests and T005's three fail on an extract of aac4d8c5 and pass here, with the go version the real-go case ran on; record that turbo 1.x honouring of `TURBO_FORCE` was not tested — `.dk/specs/845-gate-cache-off/research/local-proof.md`
