---
id: "023"
title: "install.sh survives a 3.x project; ~ is never a project"
kind: "bugfix"
status: "complete"
owner: "Nick King"
created: "2026-10-24"
updated: "2026-10-24"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: a good install finishes, and the home directory is never mistaken for a project

## Outcome

`install.sh` completes when a registered project is still on dkify 3.x; that project is named and left alone. A command run anywhere under `~` no longer treats `~` as a dkify project because of the machine config in `~/.dk/`.

## Current state (verified)

- `sync_registered` returned the worst exit of every project, and `_sync` returns 1 for a live 3.x manifest (`src/dkify/scaffold.py:321-329`, `:494-497` at f4af66f9); `install.sh:55` then died with "dkify setup failed" (#853).
- `paths.find_project` walked every ancestor with no stop at `dk_home()` (`src/dkify/paths.py:30-36`), so `~/.dk/config.toml` made `~` a project (#855).

## Behaviour (kind: bugfix)

- **Current:** `setup --sync-all` exits 1 with one 3.x project registered; `find_project(~/notes)` returns `~`.
- **Expected:** exit 0, a `registry.legacy` event naming the 3.x project, which is not rendered; `find_project(~/notes)` is None.
- **Unchanged:** unreachable projects are still kept and named (`registry.unreachable`), non-projects still pruned; a real project under `~` is still found.

## Workstreams

### W1. Hold 3.x projects in sync-all; skip dkify home in find_project (P1)

- **Done when:** `test_setup_sync_all_names_a_3x_project_and_still_exits_zero` and `test_find_project_never_takes_dkify_home_for_a_project` fail on f4af66f9 and pass after.
