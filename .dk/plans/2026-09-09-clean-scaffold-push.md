# Plan — commit the clean scaffold/install state; exclude own-work to its own branch (2026-09-09)

## Goal

The leftover working-tree clutter (`setup-runtime.sh` fix, `.gitignore` telemetry hunks,
the `dk.state` plan, an untracked generated `Makefile`, `uv.lock`, a config version bump,
and a re-rendered manifest) gets reconciled into **one clean commit that is the repo's
scaffold/install state**. Unrelated in-flight feature work is **excluded** to its own WIP
branch so the scaffold commit is reproducible and `git status` on main ends clean. The
exclusion rule is recorded durably for every future push.

## Classification (file → SCAFFOLD | OWN-WORK)

| file | class | why |
|---|---|---|
| `.dk/config.yaml` | **SCAFFOLD** | only the `version: 2.0.0 → 2.0.1` field the last upgrade wrote (install bookkeeping) |
| `.dk/manifest.json` | **SCAFFOLD** | 218→218 entries; sha content reflects the 2.0.1 agent-surface re-render; must match templates so `dkify upgrade --check` reads clean |
| `Makefile` | **SCAFFOLD** | dkify-generated root Makefile (manifest already records it as `generated`); `.dk/make/` is tracked but the root file was a never-committed gap |
| `uv.lock` | **SCAFFOLD** | in-sync uv dependency lock (`uv lock --check`: 30 packages); reproducible dev install |
| `.dk/memory/principles.md` | **SCAFFOLD (doc)** | add Rule 7 — the durable exclusion requirement every agent reads |
| `.dk/memory/decisions.md` | **SCAFFOLD (doc)** | D020 records the rule |
| `.dk/plans/2026-09-08-clean-scaffold-push.md` | **SCAFFOLD (doc)** | this plan |
| `.dk/scripts/bash/setup-runtime.sh` | **OWN-WORK** | python-floor fix (PY_FLOOR_MINOR etc.) — unrelated feature; keep out |
| `.gitignore` | **OWN-WORK** | telemetry `.dk/telemetry/runs/` narrowing + stray `dk` line + trailing block — telemetry/distributor WIP |
| `.dk/plans/2026-09-08-dk-state-command.md` | **OWN-WORK** | plan for the separate future `dk.state` feature |

## Strategy

1. **Preserve own-work**: create `wip/scaffold-own-work` from the current branch and commit
   the OWN-WORK files there (preserved, off main). Push it so the work is durable.
2. **Clean scaffold commit**: checkout `main`, open `cleanup/scaffold-install`. Bring over
   the SCAFFOLD files, verify `dkify upgrade --check` is clean on the branch, and commit
   the scaffold state + the documentation with the Dkify attribution.
3. **Land**: push, PR to main, CI, squash-merge, delete branch, sync. `git status` on main
   should then be clean (own-work lives on its WIP branch).

## Non-goals

- Do NOT ship the python-floor fix, the telemetry gitignore changes, or the dk.state plan —
  they are their own future PRs from the `wip/scaffold-own-work` branch.
- Do NOT change how `dkify` works; this is repo housekeeping for a clean install commit.

## Verification gates

- `dkify upgrade --check` on the branch: 0 behind / 0 conflicts ("Up to date").
- `git status --short` on main after merge: empty (clean scaffold).
- Local full test suite still green (1610 passed) — no source changes in this commit.