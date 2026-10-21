---
id: "012"
title: "Plan: a stale central share never renders (2026-10-20)"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-stale-central-share.md"
---

# Plan: a stale central share never renders (2026-10-20)

**Branch**: `fix/stale-central-share`   **Found by**: dk-alchemy-v3's 3.9.1 pin attempt (dkav3, T028).

## Problem

Shared files resolve override > machine > central (`~/.dk/share`) > packaged. Only `dkify setup` (install.sh) writes
the central share, as a copy of the binary's packaged share. A dkify installed another way (`uv tool install …@<sha>`)
keeps rendering from the older central copy: dkav3's checkout on 3.9.1 rendered `.omp/extensions/dkify.ts` from the
3.9.0-era `~/.dk/share`, while its clean export (fresh home, 3.9.1 share) rendered the new bytes, so the two disagreed.
This machine shows the same: central share 3.8.1 under dkify 3.9.0. Doctor warns ("central share is X, dkify is Y"),
but sync, hooks and every render use the stale files silently.

## Change

- `paths.layers()`: the central layer counts only when `~/.dk/share/VERSION` equals the running dkify's version; a
  missing or different one falls through to the binary's packaged share. Read once per process (hooks stay < 80 ms).
- Matched installs are unchanged, including the `central:` source labels in `.dk/.sync.json`.
- Doctor keeps its warning, and says the stale share is now ignored until `dkify setup`.

## Tests

- `tests/unit/test_paths_layers.py`: a central share of another version (or none) is skipped; a matching one wins over
  packaged.
