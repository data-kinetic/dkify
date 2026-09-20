# Blockers — 001-pack-harness-catalog

## B001 — Feature is not implementable in this repo (2026-09-15)

Every task in `tasks.md` (T000–T097) names a path in the **dkify** repo —
`packs/validate.py`, `packs/catalog.py`, `templates/packs/*/pack.yaml`,
`src/dkify/execution/`, `schemas/dk.pack.v1.json`, `docs/`. None of them exist
in hydrogen; verified absent on 2026-09-15.

Three artifacts state the split independently:

- `tasks.md` header — "Implementation tasks for the **dkify** adaptation. This
  hydrogen repo does not implement them."
- `README.md` (spec kit) — "Draft spec kit that informs **dkify** adaptations.
  Nothing here is executable product code."
- `plan.md` — "**Implementation home:** dkify (this repo is research only)."

`dkify implement status` reports 64 pending tasks because the ledger counts
unticked rows; it does not know the rows target another repo.

**Workaround**: none. The tasks.md IDs are deliberately stable so the file can
be copied into dkify `.dk/specs/` and run there. `/dk-implement` belongs in that
repo, against that tree.

**Status**: Active
**Affects**: T000–T097 (all)

## B002 — hydrogen is not a git repository (2026-09-15)

`git status` in `/Users/nick/hydrogen` returns
`fatal: not a git repository (or any of the parent directories): .git`.

`dkify implement` takes the tree's sha before a task, runs `.dk/gates.yaml`
after, and commits on green or rolls back on red. With no git there is no
before-sha, no rollback, and no commit to record against a ledger row — the
gate half of the command cannot function, independent of B001.

**Workaround**: none applied. `git init` would satisfy the mechanism but not
B001, and creating a repo here was not asked for.

**Status**: Active
**Affects**: any task dispatched in this repo
