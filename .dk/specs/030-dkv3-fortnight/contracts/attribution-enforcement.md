# Contract: attribution enforcement at three layers (Stage 5)

The rule file is `.dk/memory/attribution.md`, read only through `attribution.load()`. The ban
list comes only from `attribution.banned_phrases()`. `[ATTRB]` `[NODUP]` `[NOLOG]`

## Layer 1 — construction: `attribution.finalize_message(message, root) -> (str, list[str])`

This is a pure function (research R9). Every commit site calls it and prints the returned
warnings to stderr:

| Site | Path |
|---|---|
| central commit (implement, auto, swarm, adopt and tick commits) | `pipeline/gitops.py` `commit` |
| saved attempts | `pipeline/gitops.py` `save_attempt` |
| lane merges | `pipeline/gitops.py` `merge` |
| remote worker | `execution/worker.py` (raw `git commit`) |
| project bootstrap | `project_cli.py` (raw `git commit`) |
| mesh git backend | `mesh/backends/git.py` `git_commit_push` |

The invariants are the same as in data-model.md: trailer-block-only stripping, one configured
trailer, a body match only warns, and `mode: none` is the identity function.

## Layer 2 — local hook

| File | Kind | Content |
|---|---|---|
| `.dk/hooks/commit-msg` | generated, manifest-tracked | runs `dkify attribution check --commit-msg "$1" --fix` when dkify is on PATH; else one stderr line and exit 0 |
| `$(git rev-parse --git-path hooks)/commit-msg` | shim, installed only when there is no hook manager | `#!/bin/sh` + `exec "$(git rev-parse --show-toplevel)/.dk/hooks/commit-msg" "$@"` |

A hook manager is detected when `core.hooksPath` is set, when `.husky/`, `lefthook.yml` or
`.lefthook.yml` exists, or when an existing `commit-msg` is not the dkify shim. dkify then
installs nothing, prints the line to add, and `dkify doctor` warns.

## Layer 3 — CI verb: `dkify attribution check`

| Form | Checks | Exit |
|---|---|---|
| `--range A..B` | every commit in `git rev-list A..B`: trailer-block banned lines | 0 clean; 1 violation (prints `<sha> <line> (rule: .dk/memory/attribution.md)`); 2 when a ref cannot be resolved |
| `--pr-body-file F` | the whole file against the ban list (a PR body has no trailer block) | 0 / 1 / 2 (file missing) |
| `--commit-msg FILE --fix` | finalizes FILE in place; warnings to stderr | 0 (the hook never blocks); 2 when FILE is unreadable |
| `--ci` | derives the range and PR body from `GITHUB_EVENT_*` (research R11) | 0 / 1 / 2 (unresolvable, including an all-zero `before` with no base) |

With `mode: none`, every form exits 0 without reading commits.

## Tag

`.dk/tags.yaml` gets `id: ATTRB`, `kind: command`, `run: "dkify attribution check --ci"`,
`must_exit: 0`, `severity: error`. It is `active: true` in this repo and `active: false` in
`templates/scaffold/tags.yaml`. `ci.yml` fetches `origin/$GITHUB_BASE_REF` before
`dkify tag check`.

## Doctor — `DK<next>` `attribution` (FR-047)

| Condition | Level | Remedy |
|---|---|---|
| `load().error` set (malformed rule file) | error | `dkify upgrade` restores the template; or fix the named line |
| `**Author identity**` line with more than one backticked value | error | keep one `Name <email>` |
| hook not installed, or shadowed by a hook manager | warn | the one line to add to the manager |
