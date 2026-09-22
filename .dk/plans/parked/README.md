# Parked plans

These are plans whose code could not be salvaged. They're kept here so the thinking isn't
lost, and they're kept out of the way so no tool mistakes them for live work:

- `.dk/specs/*` is walked into the work-item store, so a spec there shows up as open tasks.
- The plan-before-edit hook only counts top-level `.dk/plans/*.md`, so nothing in this
  directory satisfies it.

Every entry has a banner at the top of its entry file. The banner says why the plan was
parked, where the original code is preserved, and how to pick it back up. **Nothing here is
implemented on `main`.** To revive one, start a fresh feature from `main` and use the parked
plan as research input. Don't rebase the old branch.

| plan | parked | original code |
|---|---|---|
| [`002-telemetry-flip-on/`](002-telemetry-flip-on/spec.md) | 2026-09-22 | `origin/parked/002-telemetry-flip-on` (`a3b96ac`) |

## Checked and not parked

`feat/004-fleet-watcher` was also flagged as stale on 2026-09-22 (3 commits, the last two
apparently unmerged). It isn't stale. Its work landed in full through squash merges, which
is why commit hashes didn't match:
- #79 merged the watcher.
- #83 (`feat/004-fleet-watcher-detectors`) merged detectors D7–D9 and the seven-repo table.
- #86 rewrote it as `dkify fleet watch` in `src/dkify/fleet.py`.

Its plan lives in those PRs and in `fleet.py`'s docstrings. The local branch can be deleted.
Before calling a branch unmerged, compare by file, not by sha.
