# Tasks: 836-notice-and-bun-tsc

**Issues**: closes data-kinetic/dkify#838 and #839 (both reported failures fixed).

<!--
Planned on 2026-10-26 against origin/main f87126ed (dkify 3.10.1). Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: the parser change (T003) on mid with premium as the fallback (it changes what every task owns); tests on mid; the baseline and docs on fast with mid as the fallback; the proof on mid.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: …")`. Core lines: estimate +5 on 18,397. Never edit `tests/acceptance/test_budgets.py`. No doctor code, no configuration key.

Gate: `uv run --frozen dkify task verify <T>` through the verify-slot wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count (18,397); that `uv run --frozen pytest tests/unit/test_gates.py tests/unit/test_tasks_parse.py -q` (or the files that hold the declared-files and node-preset tests: find them with `grep -ln declared_files tests/ -r` and `grep -ln node_runner tests -r`) passes; and what `declared_files` returns today for ``— `NOTICE` ``, ``— `./NOTICE` `` and ``— `./src/a.py` ``, and what the node preset's tsc gate is for a bun project (paste the outputs) — `.dk/specs/836-notice-and-bun-tsc/research/baseline.md`

## Phase 2 — Red-first tests

- [ ] T002 [US1] [US2] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, next to the existing ones (`tests/unit/test_graph.py` and `tests/unit/test_gates.py`): `test_notice_is_a_declared_bare_file`, `test_a_leading_dot_slash_is_dropped_from_a_declared_path` (``./NOTICE`` and ``./src/a.py`` → `NOTICE`, `src/a.py`, none in `rejected`), control `test_commands_options_and_absolute_paths_are_still_not_declared` (`./gradlew test`, `-v`, `$HOME/x`, `VAR=1`, `/abs/p`; unmarked, passes now), and `test_node_preset_typecheck_per_runner` (bun → `bun x tsc --noEmit`; pnpm, yarn, npm → `<runner> exec tsc --noEmit`; lint and test gates unchanged for bun). Each reaches its failing point through an assertion. Record the red run in `research/red-first-T002.md` (FR-001–FR-003) — `tests/unit/test_graph.py`, `tests/unit/test_gates.py`, `.dk/specs/836-notice-and-bun-tsc/research/red-first-T002.md`

## Phase 3 — Code

- [ ] T003 [US1] [US2] [needs:T002] [kind:code] [model:mid] [fallback:premium] Make the three changes (plan.md, Design): `NOTICE` in `tasks.BARE_FILES`; `looks_like_path` drops one leading `./` before judging and `declared_files` returns the dropped form; `gates.preset` node tsc command uses `bun x` for bun. Remove T002's markers. Record the core count in the commit message (FR-001–FR-004) — `src/dkify/tasks.py`, `src/dkify/gates.py`, `tests/unit/test_graph.py`, `tests/unit/test_gates.py`

## Phase 4 — Docs and proof

- [ ] T004 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` two bullets (a row can declare `NOTICE` and a path with a leading `./`, #838; the node preset's typecheck gate is `bun x tsc --noEmit` for bun, #839); `capabilities.toml` a `[declared-notice-bun-tsc]` row (status green, stage L13) with T002's test ids — `CHANGELOG.md`, `capabilities.toml`
- [ ] T005 [needs:T003,T004] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `test_core_line_budget` and the measured delta; `git diff origin/main -- src/dkify/doctor.py src/dkify/config.py` empty; T002's tests fail on a scratch extract of f87126ed (markers removed) and pass here — `.dk/specs/836-notice-and-bun-tsc/research/local-proof.md`
