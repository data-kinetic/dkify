# dkify 3.x delivery notes

As of 2026-09-28. Written by the "dkify-v3" orchestration session. It replaces the 2026-09-27 hygiene assessment that used to live in this file; that version is still in git history (`git show HEAD:notes.md`).

## Where things stand

**Delivery is paused.** You paused it after a pilot project on 3.0.0rc4 hit Python and uv-workspace gaps (see [Known problems](#known-problems-in-300rc4)).

- **Stopped:** the 3.1.0rc1 version bump, the verification agent, the gate watcher and the scheduled watcher tick.
- **Untouched:** no release, tag or merge was made by the pause.
- **The unfinished version bump** is uncommitted in the worktree `.claude/worktrees/agent-adb6118f526b491c3`.

| Item | State |
|---|---|
| Latest published release | `v3.0.0rc4`, a prerelease: tag `c5af147` on commit `21c2d73` |
| `main` | `5ca9863`, which contains spec 015 (all six stages) and spec 016 Stage 1 |
| Spec 015, app harness (3.1) | **Complete on main.** Not yet released. |
| Spec 016, marketplace plugins (3.2) | Stage 1 merged. Stage 2 approved as PR #504 and held for the release. Stages 3–8 not started. |
| 3.1.0rc1 | Not cut. The rc4 gaps should be fixed first. |

## Releases

| Tag | Commit | Contents | Notes |
|---|---|---|---|
| v3.0.0rc2 | `d79bc46` | Hygiene batch (#470) | The release failed on install-mode-dependent tests. Tags are immutable, so it was superseded rather than re-tagged. |
| v3.0.0rc3 | `a035f2d` | #474, #478, #479, #480, #481, #482 | Suite made install-mode independent; DK-OS `/v1` mesh; run sync to DK-OS; sharded release workflow |
| v3.0.0rc4 | `21c2d73` | #485, #489, #491 on top of rc3 | ARC serve SIGTERM/SIGINT hang fixed |
| 3.1.0rc1 | none | spec 015, spec 016 Stage 1, and the rc4 fixes still to come | Held (see above) |

The DK-OS runner is pinned to rc3 through DK-OS PR #31, and DK-OS keeps running rc3.

## Changes merged to main

### Release and test infrastructure
- **#470, the hygiene batch (rc2).** Support narrowed to Claude, Codex and Goose. The owner's deleted files were restored. `QWEN.md` and one orphaned file were deleted.
- **#474, suite made install-mode independent (rc3).** Adds the `editable_install` fixture and stubs for the runtime `ready`/`retained` checks.
- **#478, test infrastructure:**
  - an autouse hermetic `HOME` fixture;
  - a PR job that tests the built wheel;
  - a parallel release suite;
  - the tested-first tag gate.
- **#482, sharded release workflow.** It builds the wheel once, tests that exact wheel in six shards plus gates, then packages it. A release run takes about 13 minutes instead of 70.
- **#500, the scaffold cache.** Test scaffolds are now built in a staging directory and renamed into place, so a failed build never poisons a worker's cache. Fixes #498, where one test poisoned an xdist worker and 54 tests failed with 87 errors.
- **Tag ruleset 24096332** is now "release tags: immutable", covering deletion, update and non-fast-forward. Its old required-status-check rule blocked every tag creation, so it was removed. The release workflow still refuses a tag unless a `workflow_dispatch` run on the same commit passed.
- **`.dk/scripts/check-frozen-schemas.py`** pins the sha256 of `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and `dk.routing.v1`. It runs as the `[FROZN]` tag, replacing a `git diff v3.0.0rc2` check that failed in CI's shallow, tagless checkout.

### DK-OS, the control plane that supersedes Carbon
- **#479, closing #372: hosted mesh and enrollment speak DK-OS `/v1`.**
  - The org is sent as an `X-DKOS-Org: <slug>` header.
  - The slug is confirmed through `GET /v1/session` and fails closed if unconfirmed.
  - The client wire is pinned by `fixtures/contracts/dkos-mesh-client/v1.json`.
  - Doctor code DK056.
- **#480 and #481: operational run sync posts `dk.run.sync.v2` to `POST /v1/run-sync`.** One idempotency key per envelope, handling of a final 400 or 409, replay, and discard of locked or held runs. Pinned by `fixtures/contracts/dkos-run-sync/v1.json`.
- **#472:** `sync-models` calls `dkd route --list-models`.

### Execution fixes
- **#485, #489 and #491: ARC serve no longer loses SIGTERM or SIGINT and hangs.** Both signals go through one stop event, the waiter is released, and an inherited SIGINT ignore is kept. The write-up is in `.dk/bugs/2026-09-28-arc-serve-sigterm/`.
- **#487 and #495:** the ingest poster never starts without `DK_EVENTS_TOKEN`, and tests no longer inherit exported ingest URLs.

### Spec 015, the app harness (ships in 3.1)
Harnesses live at `harness/<name>/harness.yaml` (`dk.app-harness.v1`). Each skill renders to Claude, Codex and Goose as `<name>-<verb>`.

| Stage | PR | What it delivered |
|---|---|---|
| 1 | #486 | Command registry (`command_registry.py`: `Owner`, `Registry.build/register/resolve`), app-harness model and validation, render plumbing (`escape_body_braces`), frozen-contract pins |
| 2 | #488 | Harness rendering live in `init` and `upgrade`, stale-render detection, and a regression gate for projects with no `harness/` |
| 3 | #496 | `dkify harness verify`, removal, namespaces. After review: the describe timeout is bounded, output is redacted before it is cut [NOLOG], and a hand-made file at an app render path is never adopted |
| 4 | #493 | Ledger and invocation use dashed command IDs. App runs are withheld from the wire (`app-command-local-only`, fail-closed `wire_refusal`) and owner-stamped |
| 5 | #499 | All 64 pack commands renamed `<slug>.<cmd>` → `<slug>-<cmd>`. The upgrade step `pack_command_ids` migrates old projects in one run: it keeps edited files, reports blocked renames and suggests `upgrade --packs`. The context block lists IDs from the registry |
| 6 | #502 | The `## App commands` context section; a pack deprecation notice on stderr; the `[NOHRN]` read-only gate; the authoring guide `docs/user-guide/harnesses.md`; release notes `docs/releases-3.1.md`; deterministic pre-release handling in `requires.dkify` |

### Spec 016, marketplace plugins (ships in 3.2)
- **Stage 1 (#497): formats and the manifest save guard.**
  - `dkify.marketplace` with `content_hash`, the `dk.marketplace.v1` index, `dk.plugin.v1` with a secret scan, and the `dk.lock.v1` lock (written atomically, deleted when empty).
  - A `sources` record in `.dk/manifest.json`. **Schema 2 is written only once a plugin is installed.**
  - `manifest.save` refuses a newer or invalid manifest (`ManifestRefused`), and `require_writable` runs before any write.
  - The `marketplace.sources` config key and three new schemas.
  - Doctor codes renumbered to DK057–DK064.
- **Stage 2 (PR #504, approved, held for the release): sources, a hardened `git.py`, the cache and resolve.** Details are under [Plugins and marketplace](#plugins-and-marketplace).

### Repositories
- The private marketplace `data-kinetic/dkify-marketplace-private` was created, as the spec requires.
- The public marketplace `data-kinetic/dkify-plugins` was created with an empty index and is not configured by default.

## Owner rulings in effect

- **Command IDs use dashes** (`<name>-<verb>`) everywhere. Dotted IDs are migrated.
- **DK-OS v3 supersedes Carbon.** Plugins and harnesses come first, then dkify is wired to DK-OS.
- **The plugin and harness split** is decision D027 and plan `.dk/plans/2026-09-27-plugin-harness-split.md`.
  - Plugins: plane, hubspot, google, slack and plaid.
  - Harnesses: cf, cap, gtm, pitch, ops, kw and ci, all in the private marketplace.
  - Connectors become the hubspot and google plugins.
  - Plugins and harnesses stay private for now, but the public path is built and tested.
- **Each session runs a project-local dkify that matches the pin** (ruling "b"). The global dkify is not shared, and the pin-aware launcher is #494.
- **Use `dk-*` skills,** never superpowers.
- **Attribution.** Author `Dkify by Data Kinetic <dkify@datakinetic.com>`, and every commit and PR ends with "Buy the ticket. Take the ride." plus `Co-Authored-By: Dkify <dkify@datakinetic.com>`. No Claude, GPT or "Generated with" lines.
- **Merges to DK-OS main** are yours to decide, in the dk-os-v3 session.
- **T003 fixtures.** You approved verbatim copies of the live marketplace indexes, but the auto-mode classifier still refuses reading the private repo. The fixtures stay hand-written (D-016-21) until a Bash allow rule is added.

## Important details about the application

### Wire contracts and the rollback floor
- **Frozen contracts:** `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and `dk.routing.v1`. Every change must pass `check-frozen-schemas.py`.
- **Manifest schema 2 (016 Stage 1) sets the rollback floor.** 3.0.0rc4 and older read a schema-2 manifest as "future" with no entries. Their `pack add` then saves it as schema 1, **losing every manifest row**. The safe floor is **3.1.0rc1, becoming 3.1.0 once released.**
- **Two endpoints are easy to confuse.** Telemetry ingest (`/harness/runs`) is not the execution path. Execution is `runs/dispatch` plus a placement provider.

### Tags enforced by `dkify tag check`
| Tag | Rule | Enforcement |
|---|---|---|
| `[NOLOG]` | No secrets in output | grep |
| `[FROZN]` | Frozen contracts stay byte-identical | `python3 .dk/scripts/check-frozen-schemas.py` |
| `[NOHRN]` | dkify never writes under `harness/` | `python3 -m pytest -q -p no:cacheprovider tests/test_app_harness_readonly.py` |
| `[NOLEAK]`, inactive | Private content never leaves | **Still points at `.dk/.venv/bin/pytest`. Fix it before activating (016 T033), or CI fails with exit 127, as NOHRN did.** |

### Doctor codes
| Range | Owner |
|---|---|
| up to DK055 | existing checks |
| DK056 | DK-OS mesh (#479) |
| DK057–DK064 | spec 016, reserved |
| DK065 and up | free. Spec 030 (PR #505) was asked to use DK065 and DK066. |

### App harnesses
- **Authors pin** `requires.dkify: ">=3.1.0rc1,<4"`. A pre-release satisfies a range only when the range names a pre-release. This is now deterministic; before, it varied between `packaging` 25 and 26.
- **`harness verify` exit codes:** 0 ok, 1 findings, 2 usage or no supported agent, 3 pin refusal.
- **A harness with zero skills is invalid** (amendment A004). Delete `harness.yaml` to remove a harness.
- **A hand-made file at a render path** is never adopted. Move it aside, or run `upgrade --force`, which backs it up first.
- **Harness descriptions** that contain generated-block markers are refused.

### Plugins and marketplace
- **Sources:**
  - `owner/repo` maps to GitHub HTTPS, and local sources start with `./` or `../`.
  - Refused: `http://`, `git://`, credentials in a URL, query strings and `ext::`/`fd::` locations.
- **Git and credentials:**
  - git ≥ 2.24 is required, and `git.py` is the only module that spawns git.
  - The user's git credential helpers are tried first, then `gh`. If access fails and `gh` is installed, dkify retries once using `gh` only.
- **Git hardening:**
  - Repository-local `GIT_*` variables are dropped.
  - Fetches use `fetch.fsckObjects`, with hooks and submodules off.
  - Each call has a 300s wall clock plus HTTP low-speed limits.
- **Cache:** per user; a `DKIFY_CACHE_DIR` or XDG cache path is honoured only if it's absolute. A `flock` is taken per `(name, sha)`, every use re-hashes, and `.git` segments and symlinks are refused.

## Lessons learned

### Process
1. **Our gates only covered the project layouts we test.** rc4 shipped Python and uv-workspace gaps because every fixture is a single-package project. **Pilot each release candidate on a real project, including a uv workspace, before tagging.**
2. **Independent review earned its cost every time.** Review found real defects in every stage that looked green:
   - a manifest wipe through old `pack add` (#497);
   - `GIT_DIR` redirection and SHA command injection in the git module (#504);
   - AGENTS.md growing on every upgrade from marker injection (#502);
   - dead dotted IDs left in the context file (#499);
   - an unbounded timeout and a partial token leak (#496).
3. **A tag check can pass locally and fail in CI.** `[NOHRN]` passed only because an agent had symlinked `.dk/.venv` to its private venv. Run gates in a clean tree without local shims, and write enforcement commands that don't assume a venv path.
4. **One process for version bumps.** Bumps must run `uv lock`: `uv.lock` has been stuck at 3.0.0rc1 through rc2, rc3 and rc4. Mirror the previous bump (`b44744d`) and change only dkify's own entry.
5. **A slow CI run isn't a hung one.** I cancelled an rc3 run that was only slow on a two-core runner. Sharding (#482) fixed the time, and a lost runner shows up as a failure with no failed step and no log.
6. **Give each agent its own scratch venv.** Agents that shared venvs overwrote each other's installs.
7. **Never route around a permission refusal.** Surface it and let you decide. Splitting a compound command because the worktree guard asks for it is fine.
8. **Don't move main under a release.** Hold unrelated PRs until the tag lands.
9. **Changing the global dkify breaks other sessions.** Reinstalling it globally broke DK-OS's rc3-pinned checkout, which led to the project-local ruling.
10. **Check a worry against the code before raising it.** An overlap I suspected between spec 030 and spec 011 turned out not to exist. An `err` from the watcher and a "LIVE" DK-OS host were a network blip and a bug in the watcher script, not real events.

### Technical
- **Tags are immutable.** A failed release is superseded by the next rc, never re-tagged.
- **Old code can rewrite a newer file format.** Every load-then-save path needs a state guard, and the guard belongs inside `save`.
- **Redact first, then cut.** Cutting first can leave a partial secret that the redactor no longer recognises.
- **A process waiting on pipes can hang forever.** Use temporary files, or kill the process group, when a child can leave grandchildren holding the pipes.
- **Test caches must be built atomically.** Build in a staging directory, then rename, or one failed build poisons later tests.
- **The zsh `$var:r` modifier breaks git refspecs.** Write `"${var}:refs/…"`. The shell's `sed` is GNU sed, so `sed -i ''` fails.
- **Full SHAs only.** `gh pr merge --match-head-commit` and `--force-with-lease` need the full SHA.

## Known problems in 3.0.0rc4

These come from a pilot project laid out as a uv workspace: a root `pyproject.toml` with workspace members and no package of its own. **They are reported, not yet confirmed in code.** The confirming check was stopped by the pause.
1. **Stack detection runs only at `init`.** When a repo becomes Python later, `upgrade` never offers the Python gates. The preset's mypy and pytest commands also fail in a workspace layout.
2. **`.dk/.venv` setup reads only the root `pyproject.toml`,** so the app isn't installed, yet it still reports "runtime ready". The workaround is to sync the app with `uv sync --inexact`; without `--inexact`, uv removes the ruff and mypy already installed.
3. **The missing-dependency check can't see the app's dependencies.**

Also open:
- **#503:** `upgrade --check` reports AGENTS.md and .goosehints as "added" after `pack add`.
- **Stage 2 review leftovers, for Stage 3:**
  - an interrupted download is reported as an integrity failure;
  - cache listings must skip `*.lock` files;
  - the Windows lock gives up after about 10 seconds;
  - an scp-style `user:pass@` source is still accepted;
  - a cache/lock mismatch error needs a remedy line;
  - two type-check errors in `plugin.py:194`.

## Remaining plan (paused)

1. **Confirm the three rc4 gaps in code, then fix them,** with tests on a real uv-workspace fixture:
   - Build `.dk/.venv` from workspace members using `uv sync --inexact`.
   - Make "runtime ready" fail when the app isn't installed.
   - Make the missing-dependency check read the members.
   - Re-detect the stack on upgrade and offer the Python gates.
2. **Add a pre-tag pilot** on a real project to the release process.
3. **Cut 3.1.0rc1:**
   1. Bump the version and run `uv lock`.
   2. Merge the bump PR.
   3. Run `release.yml` on the merged commit.
   4. Tag only when that run passes.
4. **Merge #504** (016 Stage 2).
5. **Spec 016 Stages 3, 4 and 5 in order,** with Stages 6 (leak rule) and 7 (`marketplace validate`) alongside.
6. **Write and tag the hubspot and google plugins** in the private marketplace (X1).
7. **016 Stage 8,** which retires connectors, then release 3.2.
8. **Smaller items:** #503, and the `[NOLEAK]` enforcement path.

**Waiting on someone else:**
- **DK-OS wiring** needs a current DK-OS image deployed; the mesh endpoint returns 404.
- **PhilippSchloz's PRs.** #505 has changes requested for the doctor-code clash. #501 follows #505. #492 is re-approved and waits on him marking it ready. Merge all three after the 3.1.0rc1 tag.

**Waiting on you:**
- the live-index fixture permission rule (D-016-21);
- confirming the frozen-contract reuse (D-016-22);
- a go on spec 017, which moves `.dk/scripts`, `.dk/templates` and the command reference into the wheel;
- "resume".
