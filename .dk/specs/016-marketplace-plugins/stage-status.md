# Feature 016-marketplace-plugins — Stage Status (as of 2026-09-28)

**Branch**: per-stage worktree branches off `main` (`feat/016-sN-<slug>`), one PR each
**Feature dir**: .dk/specs/016-marketplace-plugins/
**Pipeline state**: Stage 1 merged (#497); Stage 2 implemented on `feat/016-s2-sources`, awaiting PR and merge
**Current stage pointer**: Stage 2
**Last updated by**: /dk-implement (Stage 2, branch `feat/016-s2-sources`) at 2026-09-28

## Dashboard

Stage 1 ✅  Stage 2 ⏳  Stage 3 ⏳  Stage 4 ⏳  Stage 5 ⏳  Stage 6 ⏳  Stage 7 ⏳  Stage 8 ⏳

Legend: ✅ closed · ⏳ in progress or next up · ⏸ deferred · ⛔ blocked

Parallelism: Stages 1→2→3→4→5 are sequential (shared `install.py`, `plugin_cli.py`). After Stage 2, Stage 6 (leak) and Stage 7 (validate) run in separate worktrees beside Stages 3-5. Stage 8 is last and also waits on cross-repo X1.

---

## Stage 1 — Setup and formats (plan S0+S1) ✅

**Entry gate**: feature branch created and tasks.md generated; spec 015 DEP-1..5 on main (#486, #488, #493 merged)
**Exit gate type**: code-only-safe
**Exit gate**: unit tests pass; no user-visible change; full suite editable and wheel mode green; `check-frozen-schemas.py` passes; PR merged
**Task range**: T001-T008
**Delegated via**: /dk-implement
**PR**: #497, merged to main as 43a3e76

**Evidence (2026-09-28)**: editable suite 6536 passed, 59 skipped, 0 failed; wheel suite (`uv build --wheel`, non-editable, fresh venv) 6535 passed, 60 skipped, 0 failed; `check-frozen-schemas.py` exit 0; `python -m dkify.schemas --check` OK (25 schemas); `dkify tag check` exit 0 ([NOLOG], [FROZN]); `dkify upgrade --check` output identical to main's (only the gitignored `.env.example` line).

**Note**: T001 is verify-only: record DEP-1..5 real signatures in plan.md, and renumber the doctor block from DK057 (#479 took DK056). T008's frozen-contract pin already exists as `.dk/scripts/check-frozen-schemas.py` (015 T002): reuse it, don't add a second pin.

- ✅ T001 — Confirm DEP-1 to DEP-5 are merged on `main` (`reconcile_dropped(reconcile_owners=)`, `command_names.command_id…
- ✅ T002 — Create the `dkify.marketplace` package (a thin `__init__.py` holding only the package docstring; callers impor…
- ✅ T003 — Implement `index.py`
- ✅ T004 — Implement `plugin.py`
- ✅ T005 — Implement `lock.py`
- ✅ T006 — Add the per-owner `sources` record to `.dk/manifest.json` (rendered-from sha, content_hash, source, visibility…
- ✅ T007 — Register `marketplace: {sources: [str]}` in CONFIG_SCHEMA (absent = private default)
- ✅ T008 — Export `dk.marketplace.v1`, `dk.plugin.v1` and `dk.lock.v1` through the schema projection, regenerate the thre…

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 2 — Sources, git, cache, resolve (plan S2) ⏳

**Entry gate**: Stage 1 merged + post-merge validation passed
**Exit gate type**: code-only-safe
**Exit gate**: unit tests pass incl. the sentinel-token argv test [NOLOG]; full suite editable and wheel green; PR merged
**Task range**: T009-T013
**Delegated via**: /dk-implement
**PR**: not opened (branch feat/016-s2-sources)

**Evidence (2026-09-28, rebased on main b367531)**: `tests/test_marketplace_git.py` 64 passed, including `test_no_token_ever_reaches_argv` [NOLOG]; editable suite 6820 passed, 59 skipped, 0 failed; wheel suite (`uv build --wheel`, non-editable, fresh venv, `env -u PYTHONPATH`) 6819 passed, 60 skipped, 0 failed; `check-frozen-schemas.py` exit 0; `python -m dkify.schemas --check` OK (25 schemas); `dkify tag check` exit 0 ([NOLOG], [FROZN]); `dkify upgrade --check` output identical to main's (only the gitignored `.env.example` line).

**Review fixes (2026-09-28, after independent review of 68dd94b)**: all six must-fix and four follow-up items addressed as new commits, plus the credential-helper ruling (append `gh` after the user's helpers; one retry with the reset form on an access error; research R2 updated) and a `fix(tests):` commit for the pre-existing order bug in `test_verify_never_refreshes_the_catalogue`. Evidence after the fixes: `tests/test_marketplace_git.py` 107 passed (including a 12-process race on one cold SHA); editable suite 6863 passed, 59 skipped, 0 failed; wheel suite 6862 passed, 60 skipped, 0 failed; frozen-schemas, `schemas --check` (25), `tag check` and `upgrade --check` (identical to main's) all green.

**Requirements recorded**: git ≥ 2.24 (`--end-of-options`; checked once, named error when older). Each git call has a 300 s wall clock (the whole process group is killed) behind `http.lowSpeedLimit=1000` / `http.lowSpeedTime=30`.

**Note**: before the rebase onto b367531, `test_app_harness_verify::test_verify_never_refreshes_the_catalogue` failed in the full suite on 43a3e76 (order-dependent, passes alone); #500 fixed it on main and it passes after the rebase. `sources.problems()` is the malformed/duplicate check DK064 (T022) reuses. Fixtures use `marketplace_factory` and `plugin_cache` from `tests/marketplace_fixtures.py`.

- ✅ T009 — Implement `sources.py`
- ✅ T010 — Build the fixture marketplaces and the `marketplace_factory` fixture that replays `history.yaml` into a real g…
- ✅ T011 — Implement `git.py`, the only module that spawns git
- ✅ T012 — Implement `cache.py` source materialisation
- ✅ T013 — Implement `resolve.py`

**Deferred from Stage 2** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 3 — plugin add and list; access errors change nothing (plan S3, MVP) ⏳

**Entry gate**: Stage 2 merged + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: `dkify plugin add` works against both fixture sources; failure leaves tree unchanged (SC-004); full suites green; PR merged
**Task range**: T014-T018
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T014 — Implement the install `Changeset` (`writes`, `deletes`, `manifest`, `lock`) and `apply()`: snapshot every touc…
- ⏳ T015 — Implement install `add`. **Must include** a cross-plugin ID collision test: plugin `foo` with verb `bar-baz` and plugin `foo-bar` with verb `baz` both render `foo-bar-baz`; `Registry.register` (and the A003 overlap rule) must refuse the second install with nothing written (Stage 1 review)
- ⏳ T016 — Add `dkify plugin add` and `dkify plugin list` (offline; state `ok`, `re-render required` or `drift`) with hum…
- ⏳ T017 — Prove missing access changes nothing
- ⏳ T018 — Make `dkify init` write `marketplace

**Deferred from Stage 3** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 4 — Offline check, upgrade, update and remove (plan S4) ⏳

**Entry gate**: Stage 3 merged + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: SC-001, SC-002, SC-005, SC-006, SC-008 pass; `upgrade --check` makes no network or git call; full suites green; PR merged
**Task range**: T019-T023,T034-T038
**Delegated via**: /dk-implement
**PR**: not opened

**Note**: Doctor codes start at DK057 (see Stage 1 note).

- ⏳ T019 — Put `plugin:<name>` owners into the upgrade plan
- ⏳ T020 — Write `test_check_makes_no_network_or_git_call` (socket connect and `marketplace.git` subprocess patched to fa…
- ⏳ T021 — Add the upgrade regression with a plugin installed
- ⏳ T022 — Add doctor checks DK057–DK064 (lock parse, lock/rows mismatch, re-render required, missing `requires.env`, mis…
- ⏳ T023 — Extend `dkify check`
- ⏳ T034 — Implement `dkify plugin update <name>`
- ⏳ T035 — Implement `dkify plugin remove <name> `
- ⏳ T036 — Cover the update/remove edges
- ⏳ T037 — Prove dkify never writes Claude marketplace keys
- ⏳ T038 — Write `test_public_lifecycle_without_credentials` (`HOME`, `GH_TOKEN` and `gh` removed; add, `upgrade --check`…

**Deferred from Stage 4** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 5 — Plugin runtime and exec (plan S5) ⏳

**Entry gate**: Stage 4 merged + post-merge validation passed
**Exit gate type**: runtime-green
**Exit gate**: exec works on cold and warm cache; `.dk/.venv` untouched; full suites green; PR merged
**Task range**: T039-T040
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T039 — Build a plugin's runtime venv in the cache with `uv` (research R4), pinned to the lock SHA and rebuilt when th…
- ⏳ T040 — Add `dkify plugin exec <name> `

**Deferred from Stage 5** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 6 — Leak rule on every outbound path (plan S6) ⏳

**Entry gate**: Stage 2 merged (runs in its own worktree beside Stages 3-5)
**Exit gate type**: code-only-safe
**Exit gate**: SC-003 suite passes over the whole inventory; `[NOLEAK]` active and `dkify tag check` passes; full suites green; PR merged
**Task range**: T024-T033
**Delegated via**: /dk-swarm
**PR**: not opened

**Note**: T024 adds `PLUGIN_COMMAND_LOCAL_ONLY` and `LOCAL_ONLY["plugin"]` (`plugin-command-local-only`), mirroring the app pair, to the LOCAL_ONLY table beside app/unowned (015 Stage 4's `wire_refusal`), not a second mechanism.

- ⏳ T024 — Implement `leak.py`
- ⏳ T025 — Apply the leak check to operational run sync
- ⏳ T026 — Feed the v2 `feature` section's task-node files into the `RecordView` and withhold the whole envelope when the…
- ⏳ T027 — Apply the leak check to feature publication before the `features/sync` POST (task-row files plus artifact path…
- ⏳ T028 — Apply the leak check per outbox item before `post_to_sink`
- ⏳ T029 — Apply the leak check in the local worker before `…/events` and `…/result`, abandoning the lease with reason `l…
- ⏳ T030 — Apply the leak check before the DK-OS result `_post`, exiting with the refusal on stderr instead of posting (i…
- ⏳ T031 — Apply the leak check in `dkify runs submit` before the `runs/dispatch` POST (exit 1 with the refusal line), re…
- ⏳ T032 — Write the SC-003 suite parametrised over `INVENTORY_IN`
- ⏳ T033 — Flip `` to `active

**Deferred from Stage 6** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 7 — marketplace validate for authors (plan S7) ⏳

**Entry gate**: Stage 1 merged + T010 fixtures on main (i.e. Stage 2 merged); runs beside Stages 3-5
**Exit gate type**: code-only-safe
**Exit gate**: all six SC-007 defect classes refused; full suites green; PR merged
**Task range**: T041-T044
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T041 — Implement `validate.py` structural checks, reporting all findings
- ⏳ T042 — Add the tag checks
- ⏳ T043 — Add the public-source checks
- ⏳ T044 — Add `dkify marketplace validate ` (`dk.marketplace.validate.v1`), register the sub-app, and add the defect fix…

**Deferred from Stage 7** (with explicit reason + natural reschedule):
- (none yet)

---

## Stage 8 — Connectors retired; sweep, docs, final verification (plan S8) ⏳

**Entry gate**: Stages 1-7 merged AND X1 done: hubspot and google tagged in data-kinetic/dkify-marketplace-private with validate CI green (checked by hand, recorded here)
**Exit gate type**: runtime-green
**Exit gate**: SC-009, SC-011 pass; full suite, schemas --check, tag check green; `upgrade --check` reads Up to date; PR merged; then 3.2 release via test-then-tag
**Task range**: T045-T050
**Delegated via**: /dk-implement
**PR**: not opened

- ⏳ T045 — Add `RETIRED_PACKS` so `dkify pack add connectors` fails with the stem naming `dkify plugin add hubspot` and `…
- ⏳ T046 — **Entry condition
- ⏳ T047 — Write the SC-011 sweep ``
- ⏳ T048 — Write the plugins user guide (sources, add/update/remove/list/exec, the lock, offline check, leak-rule refusal…
- ⏳ T049 — Write the 3.2 release notes
- ⏳ T050 — Run the full suite (`.dk/.venv/bin/pytest -q`), `python -m dkify.schemas --check`, `dkify tag check`, and `dki…

**Deferred from Stage 8** (with explicit reason + natural reschedule):
- (none yet)

---

## Cumulative production state

| Change | Where | Reversal |
|---|---|---|

(Populated as each stage closes. Empty until Stage 1 closes.)

---

## New decisions by stage

- (Populated as each stage closes with any new D-numbered entries from .dk/memory/decisions.md)

---

## Recommended pre-merge actions

1. (none yet)

---

## Next action

Push `feat/016-s2-sources`, open the Stage 2 PR (T009-T013) against main, and merge it; Stage 2 is not closed until then. After merge, cut `feat/016-s3-add` from main for Stage 3 (T014-T018); Stage 6 (leak) and Stage 7 (validate) may then start in their own worktrees.
