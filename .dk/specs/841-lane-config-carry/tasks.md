# Tasks: 841-lane-config-carry

**Issues**: closes data-kinetic/dkify#846 and #832 (one mechanism, one PR; ruled by Philipp on 25 Oct).

<!--
Planned on 2026-10-27 against origin/main aac4d8c5. Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: baseline and docs on fast with mid as the fallback; tests and the proof on mid; the code row on mid with premium as the fallback (one helper and three lines in `prepare`).

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: …")` and fail through an assertion on main. Core lines: estimate +12 to +16 on 18,542. Never edit `tests/acceptance/test_budgets.py`. No new configuration key, no doctor code.

Gate: `uv run --frozen dkify task verify <T>` through the verify-slot wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count (18,542 expected); that `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_swarm.py` passes (or which tests fail on main); and the reproduction on main: a scratch repo built like `make_repo` in `tests/acceptance/test_swarm.py` whose `.dk/config.local.toml` sets `[gates] lane = ["ok"]` and `budget = 3`, `swarm prepare --task T001`, then `dkify --json config get gates.lane` and `gates.budget` inside the lane (expect `[]` and `0`), and the lane's `verify_timeout_ms` against `gates.verify_timeout_ms` for the lane's own config; delete the scratch directory by its exact name — `.dk/specs/841-lane-config-carry/research/baseline.md`

## Phase 2 — Red-first tests

- [ ] T002 [US1] [US2] [US3] [kind:test] [model:mid] [fallback:premium] Write the tests, red first, in `tests/acceptance/test_swarm.py` (reuse `make_repo`, `Repo.result`, `Repo.work`): `test_a_lane_reads_the_leads_local_gate_settings` (local file with `[gates] lane = ["ok"]`, `budget = 3`, `budget_timeout_s = 7`; inside the lane `config get` returns them; the lane's `verify_timeout_ms` is `(gate timeouts + 60 + 7) * 1000` from those values; manifest `local_config` true; lane entry `copied`; the brief names the file and says it is a snapshot), `test_a_lane_without_a_local_file_is_unchanged` (control, unmarked: `[]`, `0`, entry `absent`, no file in the lane, manifest false), `test_the_carried_file_is_a_copy_never_a_link` (the lead's file a symlink to a file outside the repo: the lane's is a regular file with the content; target and link unchanged; and a second case where HEAD tracks a link at that path: the lane's copy replaces it, the target unchanged), `test_an_unreadable_local_file_skips_the_carry_and_warns` (a dangling link: prepare exits 0, entry `absent` or `skipped`, lane has no file; chmod 000 case: `skipped: …` and a warning; skip the chmod case when running as root), `test_verify_and_merge_never_commit_the_carried_file` (a lane works and verifies done and merges: the file is in the lane's worktree, in no commit of the lane's branch nor of the lead's, `git ls-files` lacks it, the lead's file is byte-identical), `test_a_later_edit_in_the_lead_does_not_reach_a_prepared_lane`. Each red test reaches its failing point through an assertion (not an exception). Record the red run in `research/red-first-T002.md` (FR-001–FR-006) — `tests/acceptance/test_swarm.py`, `.dk/specs/841-lane-config-carry/research/red-first-T002.md`

## Phase 3 — Code

- [ ] T003 [US1] [US2] [US3] [needs:T002] [kind:code] [model:mid] [fallback:premium] Add the carry (plan.md, Design): `_carry_local_config` after `_write_text` in `swarm.py`; in `prepare` the manifest field, the call right after `git worktree add`, the `brief_text` argument and the `local_config` key in the lane's result entry; in `brief_text` the bullet. Remove T002's markers. Record the core count in the commit message (FR-001–FR-007) — `src/dkify/swarm.py`, `tests/acceptance/test_swarm.py`

## Phase 4 — Docs and proof

- [ ] T004 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (`swarm prepare` copies the lead's `.dk/config.local.toml` into each lane once, so a lane reads the lead's gate lane set, budget and worker settings and its verify timeout matches the brief; a copy, never a link; closes #846 and #832); `src/dkify/share/commands/dk-swarm.md` one sentence in "Each wave" step 1 (the lanes read a snapshot copy of your `.dk/config.local.toml`, taken at prepare; edit it before prepare, not during a wave); `capabilities.toml` a `[lane-config-carry]` row (status green, stage L13) with T002's test ids — `CHANGELOG.md`, `src/dkify/share/commands/dk-swarm.md`, `capabilities.toml`
- [ ] T005 [needs:T003,T004] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `test_core_line_budget` and the measured delta; T002's tests fail on an extract of aac4d8c5 and pass here; `git diff origin/main -- src/dkify/config.py src/dkify/taskrun.py src/dkify/gates.py` empty; a real `swarm prepare` in a scratch repo shows the lane's `config get gates.lane` and the brief's line — `.dk/specs/841-lane-config-carry/research/local-proof.md`
