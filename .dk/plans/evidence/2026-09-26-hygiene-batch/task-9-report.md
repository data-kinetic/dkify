# Task 9 — legacy distributor retirement [NOLOG]

Implemented against accepted Task 8 product base `1df3aa6` (controller docs checkpoint `072b017`). No staging, commits, live generated-state edits, external actions or full CI.

## Result

Upgrade retires `.dk/distributor/` whether mode is on or off, before artifact planning. The installed package is the runtime authority; lane migration no longer refreshes or consults obsolete vendored code. Required retirement failures enter the existing blocked-migration path and retain the old version pin.

`retire_tree(root, rel, register, dry)` returns `RetireReport(deleted, backed_up, kept)`. It inventories all entries without following links, including caches and `.venv`. Only regular files with trusted per-path release/manifest hashes are deleted without backup. Unknown/edited regular files and link text/type are copied through anchored no-follow descriptors into an exclusive UTC/UUID slot. Every copy and the complete source inventory are reverified before atomic publication; file and directory fsync precede deletion. Source identities, types, bytes/link text and ancestor identities are checked again before removal. Unsupported special files and linked roots are refused. Partial deletion is retryable and never overwrites earlier backups. Failed staging slots are retained as evidence, with source files intact.

The pinned-release generator now treats the entire distributor tree as retired, while retaining its installed package source. The committed register covers every regular distributor file in the 2.5.1, 2.6.0 and rc1 archives. Ordinary tests require no Git history; regeneration still uses only the three pinned releases.

Make retirement removes only exact unindented contributed registration lines, preserving custom targets, recipes, comments and other registrations. Legacy cache-ignore rules are removed only after successful tree retirement; failed retirement keeps those rules. Backup exclusion is included in the shared ignore artifact. `--adopt` remains non-retiring; CHECK snapshots include all bytes, symlink text, entry modes/mtimes and Git index content.

## Exact changed files

Product:
- `src/dkify/scaffold/retirement.py` (new)
- `src/dkify/scaffold/upgrade_steps.py`
- `src/dkify/scaffold/upgrade.py` (remove obsolete private helper re-export)
- `src/dkify/scaffold/init.py`
- `src/dkify/scaffold/makefiles.py`
- `src/dkify/packs/__init__.py`
- `src/dkify/packs/retired_vendored.json`
- `scripts/gen-retired-vendored.py`
- `docs/user-guide/upgrading-to-3.0.md`

Tests:
- `tests/test_retire_distributor_tree.py` (new)
- `tests/test_distributor.py`
- `tests/test_retired_vendored_files.py`
- `tests/test_retired_register.py`
- `tests/test_init_steps.py`
- `tests/golden/init/{dev,full}-{claude,three}-{on,off}.json` (8 files)
- `tests/golden/upgrade/{rc1_project,scaffold_251,scaffold_260}.json` (3 files)

Plan: `.dk/plans/2026-09-27-task9-retire-distributor.md`.

Controller/owner changes remain untouched: `.cursor/hooks/state/continual-learning.json`, `AGENT_HANDOVER.md`, `LICENSE`, `index.html` deletions; untracked DK-OS plan. No historical archive or frozen schema changed (`git diff --name-only -- tests/fixtures schemas` empty).

## Verification

All pytest commands used:

```
DKIFY_UPDATE_HOME=/tmp/dkify-task9-update
GIT_CONFIG_COUNT=1
GIT_CONFIG_KEY_0=commit.gpgsign
GIT_CONFIG_VALUE_0=false
.dk/.venv/bin/pytest -q <selection>
```

RED before implementation: `tests/test_retire_distributor_tree.py` → **5 failed in 2.18s**. Two missing API failures plus all three historical fixture trees remained (`task-9-red.log`). Initial GREEN on the same five tests: **5 passed in 3.61s** (`task-9-green-initial.log`).

Final focused evidence:
- `tests/test_retire_distributor_tree.py` → **30 passed in 17.38s**, after final no-follow/nonblocking read hardening (`task-9-final-safety.log`). Real subprocess estimate and dry-run execute after actual rc1 upgrade under a socket-connect ban, with isolated HOME and no central/legacy runtime created.
- `tests/test_retire_distributor_tree.py tests/test_retired_register.py tests/test_retired_vendored_files.py tests/test_task6_retirement_safety.py` → **50 passed in 22.98s** (`task-9-safety-final.log`). Includes on/off cases, all historical fixtures, full CHECK purity, links, `.venv`, backup corruption/copy failures, collisions, source changes, directory-link swaps, special files, interruption/retry, old-pin retention, make parse and adopt preservation.
- `tests/test_distributor.py tests/test_upgrade_refresh.py tests/test_lanes.py tests/test_gitignore.py -k 'not one_sigint'` → **250 passed, 1 skipped, 4 deselected in 144.45s** (`task-9-callers.log`). Existing skip is capability-dependent; PTY tests already accepted in Task 8 and unchanged.
- `tests/test_upgrade_steps.py tests/test_init_steps.py` → **20 passed in 11.62s** (`task-9-golden-green.log`).
- `tests/test_retire_distributor_tree.py tests/test_upgrade_steps.py tests/test_init_steps.py` → **50 passed in 34.20s** after moving retirement ahead of artifact planning (`task-9-integration-final.log`).
- `tests/test_make_scaffold.py tests/test_version_pin.py tests/test_retired_register.py tests/test_retired_vendored_files.py tests/test_task6_retirement_safety.py` → **113 passed in 29.13s** (`task-9-boundaries.log`).
- `.dk/.venv/bin/python scripts/gen-retired-vendored.py --check` → exit 0 (`task-9-register-check.log`).
- `git diff --check` clean.

Intermediate logs retain expected obsolete vendor assumptions, the initial socket-guard test mistake (replacing socket class prevented SSL imports; corrected to ban connect methods), and one nonexistent test-module command. Those are superseded by the gates above.

Golden capture used `DKIFY_GOLDEN_DIR=/tmp/dkify-task9-goldens-{init,upgrade}` with `scripts/capture-golden.py`. Every field/path delta was inspected before copying preview JSON into tracked goldens. Full path audit: `task-9-golden-audit.md`. Accepted deltas: distributor file/tree removal, Task 8 venv_path/config and bootstrap changes, inherited status-brief hash, and ignore contributions. Archives and execution/routing contracts are unchanged.

## Self-review and remaining controller gates

Reviewed complete ancestry (including `.dk`), both staging and published backup paths, source/destination type checks, exclusive collisions, durability, unknown cache/venv content, link text preservation, post-copy and pre-unlink races, partial retries, exact make/ignore ownership and blocked pin behavior. Changed source reads use O_NONBLOCK so a raced FIFO cannot hang a regular-file read. No cache/venv exception authorizes silent deletion.

Conservative limitations: special filesystem entries require manual resolution; linked tree roots are refused; failed/incomplete backup slots and successful old backups consume disk until the owner removes them. An active process using the legacy tree should be stopped before upgrade; this task does not migrate running processes. CHECK uses `<UTC-stamp>` to show deterministic prospective backup paths; actual apply prints the unique published slot.

Controller owns independent review, exact committed-wheel acceptance and Group 3 full CI. No claim of those gates is made here.

Final comment-preservation assertion: `tests/test_retire_distributor_tree.py -k check_is_pure` → **6 passed, 24 deselected in 10.34s** (`task-9-comments.log`). Every historical fixture/on-off combination now explicitly asserts that a user YAML comment survives CHECK/apply/convergence. No product edits followed the final safety run.

## Fix round 1 — descriptor binding and blocked-backup reporting

Addressed the Important and Minor findings from `task-9-review.md` against candidate `4b4a543`. The initial ancestry check did not bind the subsequent validation to the parent descriptor used for deletion. The regression schedules actual directory renames: `_parent` opens a replacement directory, then the original path is restored before validation. Old `_unlink` validated the original pathname while deleting the replacement directory's unbacked same-named file.

`_state_at(fd, name, rel)` now performs descriptor-relative inspection and includes the held parent's device/inode in the state. `_unlink` checks this state using the same fd/name it passes to `os.unlink`. Copy validates source and destination through their held descriptors; source is also rechecked through the pathname afterward. Directory removal validates its child identity through the same held parent used by `rmdir`. Publication validates both staging parent and component through the held descriptors before rename. Existing ancestry guards, source content/type checks, complete staged verification and published-backup checks remain in place.

The new regression covers distinct-content replacements and hardlinked same-inode entries at both unlink and copy boundaries. A separate actual-swap case checks directory removal. The hardlink case establishes that file identity/content alone cannot substitute for parent identity.

Failed apply output now calls prospective destinations `planned backup (may be unpublished)`, counts `planned backups`, and names the exclusively created retained backup slot, including possible `.pending` staging. The blocked-pin/copy-failure test asserts these labels and confirms no final backup is claimed to exist. Successful apply still reports actual published paths; CHECK retains the required preview wording.

Exact RED, before product edits:

```
DKIFY_UPDATE_HOME=/tmp/dkify-task9-update GIT_CONFIG_COUNT=1 \
GIT_CONFIG_KEY_0=commit.gpgsign GIT_CONFIG_VALUE_0=false \
.dk/.venv/bin/pytest -q tests/test_retire_distributor_tree.py -k parent_swap
```

**1 failed, 30 deselected in 1.25s** (`task-9-fix1-red.log`). The assertion reading `replacement/a` failed with FileNotFoundError, proving the unbacked file was deleted. Same command immediately after the core descriptor fix: **1 passed, 30 deselected** (`task-9-fix1-green.log`).

Expanded safety module after reporting changes: **32 passed in 16.70s** (`task-9-fix1-safety.log`). Final focused batch after adding copy/hardlink/directory-removal cases:

```
<same environment> .dk/.venv/bin/pytest -q \
 tests/test_retire_distributor_tree.py \
 tests/test_task6_retirement_safety.py tests/test_upgrade_steps.py
```

**48 passed in 23.39s** (`task-9-fix1-focused.log`). This includes all historical golden CHECK/apply/convergence cases. `git diff --check` clean. No full CI, staging, commits, archive/schema edits or generated live-state changes.

Fix files: `src/dkify/scaffold/retirement.py`, `src/dkify/scaffold/upgrade_steps.py`, `tests/test_retire_distributor_tree.py`, task mini-plan, this report, and the existing complete-backup-path lesson in `.dk/memory/lessons.md` (extended using the lessons-learned skill; no duplicate lesson).

Self-review: checked exact descriptor/name pairing at file deletion, directory deletion, source/destination copy verification and staging publication; checked parent identity even when replacement contents share the original inode; verified blocked output describes planned versus completed state. The original safety guarantees are retained; controller owns independent re-review and exact committed-wheel/Group 3 gates.
