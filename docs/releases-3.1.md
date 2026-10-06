# dkify 3.1.0

> **Not released yet.** The first candidate will be `3.1.0rc1`, built from main after
> spec 015 Stage 6 merges. 3.1 builds on 3.0; for the 3.0 changes and its prerelease
> status, see [releases-3.0.md](releases-3.0.md).

3.1 adds **app harnesses**: tooling that your app repository owns and dkify renders into
every agent. It makes every command ID a dashed string, deprecates packs, and lays the
groundwork for plugins (spec 016). Changes since `v3.0.0rc4`: spec 015 Stages 2–6 (#488,
#493, #496, #499 and Stage 6), spec 016 Stage 1 (#497), and #495.

## Upgrading

Install 3.1 and run `dkify upgrade` once. You do not need to change any configuration.

- **No harness and no pack:** the upgrade only moves the pin. `init`, `upgrade` and
  `--check` produce the same output, manifest and context block as before, and the
  existing goldens prove this.
- **A pack installed before 3.1:** its dotted commands are renamed to dashed ones. See
  [Dashed command IDs](#dashed-command-ids-everywhere).
- **Before you roll out,** read [Rollback floor](#rollback-floor-310rc1).

## App harnesses

You declare an app harness at `harness/<name>/harness.yaml` and write each command once,
as a `SKILL.md` in the harness. `dkify init` and `dkify upgrade` then do three things
(#488):

- render each skill into claude and codex (`.claude/skills/<id>/SKILL.md` and
  `.codex/skills/<id>/SKILL.md`) and into goose (`.goose/recipes/<id>.yaml`);
- record every render in the manifest under the owner `app:<name>`, with its source
  path and the source's hash;
- list the commands in the generated context block, in a new `## App commands` section
  that links each harness's `RULES.md` without copying it.

How renders are kept up to date:

- **Invalid input blocks the run.** An invalid harness, or a `requires.dkify` range that
  excludes the running dkify, blocks `init`, `upgrade` and `upgrade --check` before
  anything is written.
- **Stale renders.** An edited `SKILL.md` makes `upgrade --check` exit 1 and name that
  skill's renders.
- **Your edits and files are kept.** A render you edited by hand is kept and reported. A
  file dkify did not write at a render path is never adopted. Move it aside, or use
  `--force`, which backs it up first.
- **Removal.** Deleting `harness.yaml` removes the harness's unedited renders (#496).

dkify only reads `harness/`. The new `[NOHRN]` tag enforces this by hashing the tree
before and after `init`, `upgrade`, `--check`, `--force` and `harness verify`.

The format is `dk.app-harness.v1`, and the harness CLI contract is
`dk.app-harness-cli.v1`. Both schemas are in `schemas/`. The
[authoring guide](user-guide/harnesses.md) covers the fields, names, removal and CI.

## `dkify harness verify`

`dkify harness verify [NAME] [--json]` (#496) is one CI command. It proves that a
harness and its renders agree, in five checks: schema, requires, renders, CLI and
CI-skip. It writes nothing. Its exit codes:

| Code | Meaning |
|---|---|
| 0 | coherent |
| 1 | a check failed |
| 2 | verify cannot run |
| 3 | the version-pin guard refused before verify ran |

In CI, run the pinned dkify (`uvx dkify@<pin> harness verify`). Verify always checks
render paths against every installed pack's planned paths. That is stricter than a
plain `upgrade`, which checks them only with `--packs`.

## `dkify runs list`

`dkify runs list [--command ID] [--json]` (#493) lists this checkout's local runs, with
each stored command ID exactly as it was stored.

- **Aliases.** `--command` matches an ID and every legacy alias of it, so `cap.setup`
  and `cap-setup` both find a run recorded before the pack migration. Historical ledger
  rows are never rewritten.
- **App runs stay local.** An app command run is recorded in the ledger under its dashed
  ID. dkify withholds these runs from run sync and telemetry export under the named
  refusal `app-command-local-only`, and sync reports how many it withheld.
  `dkify runs submit` refuses them before making any network call. A DK-OS handoff is
  deferred until after spec 016.

## Dashed command IDs everywhere

A command ID is now one dashed string, `<name>-<verb>`, wherever it is stored, shown or
typed: `/dataset-onboard` in claude and goose, `$dataset-onboard` in codex. No dotted ID
remains. A command registry decides who owns an ID (core, a pack or an app harness),
instead of the ID's shape deciding (#486, #493).

Pack commands were renamed in the wheel (#499). For example, `cap.setup` is now
`cap-setup`, and `pack new` scaffolds `<name>-setup`. The pack validator rejects a
dotted name and says to rename it to `<slug>-<cmd>`.

`dkify upgrade` migrates an installed pack once, row by row, with or without `--packs`:

- A dotted render you never edited is removed along with its manifest row. The dashed
  render is written and recorded.
- A dotted render you edited is kept, is reported, and keeps its row. The dashed render
  is still written.
- `upgrade --check` lists every pending rename, exits 1 while any rename is pending, and
  writes nothing.
- A dotted pack ID in `.dk/pipelines/auto.yaml` is rewritten to the dashed ID, and the
  rewrite is reported.
- Ledger rows keep the IDs they were stored with.
- After a bare `upgrade` renames a pack's commands, the summary tells you to run
  `dkify upgrade --packs` to refresh the pack's own docs and runtime.

## Packs are deprecated

`dkify pack add` prints this line to stderr:

```
packs are deprecated and will be removed in dkify 4.0; move app tooling to harness/<name>/harness.yaml
```

The install, stdout and exit code are unchanged. Packs keep working throughout 3.x.

## Groundwork for plugins (spec 016 Stage 1)

3.1 includes the formats for marketplaces and plugins (#497). No 3.1 command installs a
plugin yet.

- The new schemas `dk.marketplace.v1`, `dk.plugin.v1` and `dk.lock.v1` are exported to
  `schemas/`.
- `.dk/config.yaml` accepts `marketplace: {sources: [...]}`.
- `.dk/manifest.json` gains a per-plugin `sources` record. A manifest with that record is
  written as **schema 2**. A manifest without it is still written as schema 1, byte for
  byte. Only an installed plugin writes the record, so no 3.1 project writes schema 2
  yet.
- **The manifest save guard.** `manifest.save` refuses a manifest that is newer than
  this build understands, or that has a `sources` row it cannot trust
  (`ManifestRefused`). Every command then prints the reason on stderr and exits 1,
  without a traceback and without writing. `dkify doctor` reports an untrusted row as
  DK004.

## Rollback floor: 3.1.0rc1

**3.1.0rc1 (3.1.0 once released) is the oldest version you can safely roll back to.**
A dkify of 3.0.0rc4 or older does not understand a schema-2 manifest: its `pack add`
over one rewrites `.dk/manifest.json` and loses every manifest row, not just the
`sources` record. 3.1 reads schema 2 and refuses a manifest newer than it understands,
or one with an untrusted `sources` row, instead of rewriting it. No 3.1 command writes
schema 2 yet, but treat 3.1.0rc1 as the floor from now on, so that the first plugin
install does not strand a project with an older dkify.

## Fixes

- **Tasks clean up after themselves (DKOSPLAT-103).** Cleaning a Mac by hand once
  removed 114 orphaned Docker volumes and 7 test containers whose task worktrees were
  gone. Gates now get `DK_RUN_ID`, `DK_TASK_ID` and `DK_WORKTREE`. An optional
  `teardown:` in `.dk/gates.yaml` runs after every task, whatever its outcome, with its
  output in the task's transcript. After the teardown, dkify removes containers and
  volumes labelled `dk.run=<run_id>`, and says so loudly if that fails. The new
  `dkify clean` (and `--dry-run`) removes leftovers across the machine:
  - `dk.run` resources whose run is finished or whose worktree is gone;
  - resources under a project's own worktree label, such as dk-os's `dkos.test-db`
    (`clean.worktree_labels`), once their path is gone;
  - the project's own reaper (`clean.command`) also runs.

  A resource with any label valued `shared`, which is how dk-os marks its one shared
  test container, is never removed, and neither is an unlabelled one.

  `dkify clean` also removes this project's task worktrees and `dkify/task/*` or
  `dkify/wt/*` branches that no run accounts for, which an interrupt could leave behind
  before DKOSPLAT-102. It never removes one with commits that are not in HEAD, and it
  saves a worktree's uncommitted files to `refs/dkify/attempts/<run_id>/<task>` first.
  `dkify doctor` lists them as `DK057`, and `dkify doctor --fix` removes them. See
  [After every task](user-guide/implement.md#after-every-task-teardown-and-docker-cleanup).
- **A gate's processes end with it (DKOSPLAT-102).** A gate used to share dkify's
  process group, and a timeout killed only its shell. The test runner and its workers
  kept running under init. That happened after a timeout, after a stop reached a swarm
  lane, and after dkify itself was killed. Each gate command now leads its own session.
  dkify ends the whole group on every path, waits until no live member is left, and
  starts a watchdog that does the same if dkify is killed. A gate stopped in a swarm lane
  or dkd wave ends the task `interrupted` and keeps the work. dkd's `run_bash` tool runs
  its commands the same way. See
  [A gate's processes end with it](user-guide/implement.md#a-gates-processes-end-with-it).
  An interrupt that arrived before a task's record was written used to leave a worktree
  and a `dkify/task/…` branch that `dkify implement recover --discard` could not see.
  `implement run` and `swarm` now put each task's worktree and branch on record before
  anything is spawned, so `recover --discard` always finds them, after an interrupt and
  after a kill.
- **One CPU budget for every gate on the machine (DKOSPLAT-101).** Each test runner used
  to size itself to the whole machine. One `pytest -n auto` beside two Vitest gates from
  other sessions put a 14-core Mac at load 36. Gates now share `execution.gate_budget`
  worker slots, half the cores by default, across every project and session. A gate
  gets at least one slot and at most its `workers:`. Its command reads the number from
  `DK_GATE_WORKERS`, and from `PYTEST_XDIST_AUTO_NUM_WORKERS` for `pytest -n auto`. When
  no slot is free the gate waits and says so. After `execution.gate_budget_timeout_s`
  the task ends `gate_unavailable`, with its work kept. See
  [The machine's gate budget](user-guide/implement.md#the-machines-gate-budget).
- **The ARC ingest poster needs its token (#495).** A worker with `DK_EVENTS_URL` or
  `DK_RESULT_URL` set but no `DK_EVENTS_TOKEN` used to post every event batch
  unauthenticated. Each post was refused with a 401 and recorded as a `deliveryError`.
  Such a worker now posts nothing and prints one stderr line naming the missing
  variable. The line never includes a value. The run's outcome is the same as one with
  no ingest variables.

## Contracts

The frozen wire contracts `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and
`dk.routing.v1` are byte-identical to 3.0. `python3 .dk/scripts/check-frozen-schemas.py`
passes against their sha256 pins, and `python -m dkify.schemas --check` reports every
schema in step with its source.

What changed in `schemas/` since `v3.0.0rc4`:

- **Added:** `dk.marketplace.v1`, `dk.plugin.v1` and `dk.lock.v1`.
- **Already present:** `dk.app-harness.v1` and `dk.app-harness-cli.v1` shipped in rc4
  as groundwork.
- **Changed:** in `dk.pack.v1`, only the description text of `name`, which now asks for
  a dashed name. The schema keeps its version.
