# Tasks: 676-spec-numbers-every-ref

<!--
Row grammar: see `dkify path templates/tasks.md`.
Lanes: code and tests on `mid`, docs and setup on `fast`, with the fallback one rung up.
Use this checkout's dkify (`uv run --frozen dkify`), never the `dkify` on PATH.
Gate on this shared machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run --frozen dkify task verify <T>`. The gate is
`pytest -n auto -m "not timing" -x`.
Red-first (plan Testing strategy, research R7): a test row marks every test that fails on unchanged code with
`@pytest.mark.xfail(strict=True, reason="#704: red until T0nn")`. It appends the `uv run pytest --runxfail <ids>`
failures to its own `evidence/red-first-<story>.md`, quoting the assertion lines. The code row named in the reason removes those
markers in its own commit.
Core budget: this feature adds at most +20 non-blank lines to src/dkify (13,399 at f6212585). CORE_LINES = 13500 is
never edited here. Every code row measures it.
Contract: contracts/feature-new.md. Repro: quickstart.md. Never push, open a PR or write to Plane.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline in the evidence file: the non-blank line count of `src/dkify` at this branch's base, `uv run pytest tests/unit/test_feature_numbers.py` green, and quickstart steps 1–5 run with this checkout's unchanged dkify, each issuing `002-…` with no warning (research R1) — `.dk/specs/676-spec-numbers-every-ref/evidence/verification.md`

## Phase 2 — Red-first proofs

- [x] T002 [US1] [kind:test] [model:mid] [fallback:premium] Write the US1 unit tests of plan Testing strategy, each marked strict-xfail until T006, and record their failures: a remote-tracking `origin/topic/x` holding 007-x gives 008; a local `local/z` holding 011-z gives 012; a `1000-x` spec on a fetched `origin/main` that is not in this checkout gives 1001 (red today only because of the width); a live tip held only under `refs/dk-test/y`, with its remote-tracking ref deleted, has its 009-y counted and is never named as unfetched; 30 tips with distinct spec numbers give max+1 in at most 7 `paths.git` calls; a failing `cat-file` warns "checked against branch names only" while branch names still count. Add the unmarked control: a tip without `.dk/specs` changes neither the number nor the warnings (FR-001, FR-002, FR-006, FR-007, FR-008, SC-001, SC-004) — `tests/unit/test_feature_numbers.py`, `.dk/specs/676-spec-numbers-every-ref/evidence/red-first-us1.md`
- [x] T003 [US2] [kind:test] [model:mid] [fallback:premium] Write the US2 unit tests and record the failures of the marked ones. Strict-xfail until T007: an unfetched `topic/y` is named in exactly one warning containing `has not fetched`, `topic/y` and `fetch to check it`, and the feature is still created; JSON mode gives one `warning` event with `branches == ["topic/y"]`. Strict-xfail until T008: the shipped `dk-specify.md` says `git fetch origin` before `feature new` and names the warning. Unmarked: after `git fetch` there is no `has not fetched` warning (the planted-versus-control pair), and an offline origin gives only the existing offline warning, with no unfetched warning (FR-003, FR-004, FR-005, FR-010, SC-002) — `tests/unit/test_feature_numbers_unfetched.py`, `.dk/specs/676-spec-numbers-every-ref/evidence/red-first-us2.md`
- [x] T004 [US3] [kind:test] [model:mid] [fallback:premium] Write the US3 unit tests and record the failure of the marked one: a sibling worktree on `fix/w` holding an uncommitted `.dk/specs/020-w/` gives 021 (strict-xfail until T009). Add the unmarked control: a registered worktree whose directory was deleted is ignored, and `feature new` succeeds (FR-009) — `tests/unit/test_feature_numbers_worktrees.py`, `.dk/specs/676-spec-numbers-every-ref/evidence/red-first-us3.md`
- [x] T005 [US1] [kind:test] [model:mid] [fallback:premium] Write the black-box tests of #704's two Done-when bullets and record their failures. They run the binary with `--json` in temp repos with a bare origin and a second clone. `topic/x` holding 007-x makes the result `008-…` (strict-xfail until T006). An unfetched `topic/y` gives a `warning` event naming it, exit 0, and after `git fetch` none (strict-xfail until T007) (SC-001, SC-002) — `tests/acceptance/test_feature_numbers_refs.py`, `.dk/specs/676-spec-numbers-every-ref/evidence/red-first-done-when.md`

## Phase 3 — US1: a spec on a branch whose name carries no number is counted

- [x] T006 [US1] [kind:code] [model:mid] [fallback:premium] [needs:T002,T005] Add the `input` keyword to `paths.git` (`paths.py:86-92`). Rewrite `taken_numbers` (`features.py:100-111`) per plan Design steps 1–4, 6 and 8: (sha, name) refs; the distinct tips through one `cat-file --batch-check`; the FR-008 warning; one `git show --no-color` of the distinct trees, only when there are any; spec names by `FEATURE_DIR`, branch names by `FEATURE_REF`. Remove T002's markers and the Done-when-1 marker of T005, and measure the core delta (FR-001, FR-002, FR-005, FR-006, FR-007, FR-008) — `src/dkify/paths.py`, `src/dkify/features.py`, `tests/unit/test_feature_numbers.py`, `tests/acceptance/test_feature_numbers_refs.py`

## Phase 4 — US2: a live branch the clone has not fetched is named

- [x] T007 [US2] [kind:code] [model:mid] [fallback:premium] [needs:T003] Add plan Design step 5 to `taken_numbers`: the live tips whose own `cat-file` row is `missing` are named, sorted, in one `emit.warn` with `branches` data, worded as `contracts/feature-new.md` gives it. Remove T003's two warning markers and the Done-when-2 marker of T005, and measure the core delta (FR-003, FR-004) — `src/dkify/features.py`, `tests/unit/test_feature_numbers_unfetched.py`, `tests/acceptance/test_feature_numbers_refs.py`
- [x] T008 [US2] [kind:docs] [model:fast] [fallback:mid] [needs:T003] Change `/dk-specify` step 3 (`dk-specify.md:15-19`) to say: `git fetch origin` before `feature new` (skip it offline); if it still warns that origin has branches this clone has not fetched, report the warning with the feature created. Remove T003's guidance marker, and keep the body under the skill lint budget (FR-010) — `src/dkify/share/commands/dk-specify.md`, `tests/unit/test_feature_numbers_unfetched.py`

## Phase 5 — US3: a spec in another worktree of this clone is counted

- [x] T009 [US3] [kind:code] [model:mid] [fallback:premium] [needs:T004] Add plan Design step 7 to `taken_numbers`: `git worktree list --porcelain`, then `all_features(Path(<worktree>))` for each worktree line. Remove T004's marker and measure the core delta (FR-009) — `src/dkify/features.py`, `tests/unit/test_feature_numbers_worktrees.py`

## Phase 6 — Polish

- [x] T010 [kind:docs] [model:fast] [fallback:mid] Add one UPGRADING bullet before "**Removed:**" (`UPGRADING.md:152`), tagged `(#704)`. It says that `feature new` now counts the specs on every local and remote-tracking branch, on origin's fetched branches and in this clone's other worktrees, and that it names the branches it has not fetched. It gives the two new warnings' wording and says to fetch first (FR-003, FR-009, FR-010) — `UPGRADING.md`
- [x] T011 [kind:test] [model:mid] [fallback:premium] [intent:verify] [needs:T010] Verify and record in the evidence file, then append the changelog entry (SC-003, SC-004, SC-005, SC-006). No `xfail` marker is left in the four new or changed test files. The core line count and the feature's delta against T001's baseline are within +20; if the total exceeds CORE_LINES because other features merged first, record `T011-B001` for Philipp and stop, and never edit the budget. The whole suite passes at 2 workers, and the timing tests serially. Quickstart steps 1–5 with this branch's dkify give 008 plus the `topic/y` warning, then 010 with no warning, then 012, then 021. Step 6 on dkify's own clone gives at most 7 git calls and the milliseconds beyond `ls-remote` — `.dk/specs/676-spec-numbers-every-ref/evidence/verification.md`, `.dk/specs/676-spec-numbers-every-ref/memory/changelog.md`

## Phase 7 — CI fix round 1

- [ ] T012 [US1] [kind:test] [model:mid] [fallback:premium] [intent:verify] CI on Python 3.12 (older patch releases) fails `tests/acceptance/test_feature_numbers_refs.py` with `dkify: error: unrecognized arguments: mine`: argparse before 3.12.7 cannot take an optional (`--no-branch`) between the `action` and the optional `name` positional, so `feature new --no-branch mine` exits 2. Write the name before the flag in the acceptance helper (`feature new mine --no-branch`), and run the four feature-number test files under Python 3.12.3 as well as the gate — `tests/acceptance/test_feature_numbers_refs.py`
