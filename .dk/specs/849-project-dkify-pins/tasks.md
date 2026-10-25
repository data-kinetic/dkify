# Tasks: 849-project-dkify-pins

Source: `spec.md`, `plan.md`, `research.md`. Stages, per plan Rollout:
- Stage 1: T001–T004 (resolver, defaults, doctor, build refactor);
- Stage 2: T005–T008 (versions, dispatch, timing, sync-all hold);
- Stage 3: T009–T011 (install impact, docs).

Rows that share a file (`src/dkify/cli.py`, `src/dkify/scaffold.py`, `src/dkify/pins.py`) are ordered by the graph.

## Phase 1 — Foundational

- [x] T001 [kind:code] [model:mid] [fallback:premium] Add the pin resolver: config key, `.github/dkify.pin`, `dkify-tools.json` order, the source reported, branch and malformed values rejected, worktrees resolved from their own checkout (FR-001, FR-002) — `src/dkify/pins.py`, `tests/unit/test_pins.py`
- [x] T002 [P] [kind:docs] [model:fast] [fallback:mid] Add `[dkify] pin = ""` to the packaged defaults, with the comment `dkify config explain` prints (FR-001) — `src/dkify/share/config.defaults.toml`
- [x] T004 [P] [kind:refactor] [model:premium] Factor the build-and-install steps of `upgrade_bootstrap.prepare_candidate` into one function that takes a staged target and a destination; the upgrade tests pass unchanged (R2) — `src/dkify/upgrade_bootstrap.py`

## Phase 2 — Stories (US1 pinned dispatch, US2 sync-all hold, US3 install impact, US4 doctor)

- [x] T003 [US4] [kind:code] [model:mid] [fallback:premium] Make doctor's CI pin check use the resolver, reusing its existing codes (the upgrade v1 schemas enumerate them). `doctor.ci-pin-mismatch` names the pin, its source and the fix when the build is not active or sources disagree; `doctor.config-invalid` covers a malformed pin; an active pin raises nothing; the old `.github/` scan still runs for an unpinned repo (FR-011) — `src/dkify/doctor.py`, `src/dkify/pins.py`, `tests/unit/test_upgrade_doctor.py`
- [ ] T005 [US1] [needs:T004] [kind:code] [model:premium] Add `dkify versions add|list|remove`: trusted ref → staged source → build under `<DKIFY_HOME>/versions/<sha>/` with a receipt; list shows which repos pin each; remove refuses a pinned build without `--force` (FR-003) — `src/dkify/versions.py`, `src/dkify/cli.py`, `tests/acceptance/test_versions_cli.py`
- [ ] T006 [US1] [needs:T005] [kind:code] [model:premium] Dispatch in `cli._run` before the `--version` fast path: exec a kept build that the repo pins, keep `versions`, `setup`, `upgrade` and `doctor` on the machine build, and exit 2 naming `dkify versions add <pin>` when the build is absent (FR-004, FR-005, SC-001, SC-005) — `src/dkify/pins.py`, `src/dkify/cli.py`, `tests/acceptance/test_pinned_dispatch.py`
- [ ] T007 [US1] [needs:T006] [kind:test] [model:mid] Add a timing case: a hook in a pinned repo stays under the 80 ms budget, and `--version` in an unpinned repo under 60 ms (FR-012, SC-004) — `tests/acceptance/test_hooks.py`
- [ ] T008 [US2] [kind:code] [model:mid] [fallback:premium] Hold pinned repos in `setup --sync-all`: emit `registry.pinned` with each root, pin, source and presence, write nothing there, and finish the other repos (FR-006, SC-002) — `src/dkify/scaffold.py`, `tests/acceptance/test_sync_all_pins.py`
- [ ] T012 [US1] [needs:T005,T008] [kind:code] [model:mid] [fallback:premium] `setup --sync-all` adds the kept build each registered project pins, so a repo whose CI pin predates this feature (midnight and mega-surgeo already have `.github/dkify.pin`) does not start exiting 2 after the upgrade. A failed add is listed with its `dkify versions add` command and never fails the run (FR-003, FR-005; the intent's W2 step that the plan dropped) — `src/dkify/scaffold.py`, `tests/acceptance/test_sync_all_pins.py`
- [ ] T009 [US3] [kind:code] [model:premium] Add a read-only `setup --sync-all --plan [--previous FILE]`. For each registered repo it gives the pin status and, for unpinned repos, the `inherited-change` settings with old value, new value and the `.dk/config.local.toml` line that keeps the old one. It outputs `dk.upgrade-impact.v1` and exits 1 when anything is listed (FR-007, FR-009, R4) — `src/dkify/scaffold.py`, `src/dkify/cli.py`, `tests/acceptance/test_install_impact.py`
- [ ] T010 [US3] [needs:T009] [kind:code] [model:premium] On an existing install, `install.sh` shows the impact first. It uses `dkify upgrade --plan` for a trusted ref when the installed build has `upgrade`, and the candidate's `--plan` otherwise. It prints the listing as a clear warning before changing anything and then proceeds (owner, 2026-10-25). It applies through `dkify upgrade --apply` when it can, and leaves a first install unchanged (FR-007, FR-008, FR-010, SC-003) — `install.sh`, `tests/acceptance/test_install_impact.py`

## Phase 3 — Polish

- [ ] T011 [kind:docs] [model:fast] [fallback:mid] Document pins, `dkify versions` and the install impact in CHANGELOG and UPGRADING, and add a green `project-pins` row to the capability ledger listing the new tests — `CHANGELOG.md`, `UPGRADING.md`, `capabilities.toml`
