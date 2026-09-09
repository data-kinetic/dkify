# Plan — reconcile WIP into one elegant PR (2026-09-08)

## Goal

The working tree carries three entangled threads. Reconcile them into ONE clean,
merged, CI-green PR against main, reviewing everything as I go.

## Threads found (review complete)

1. **Sqlite store feature** (D019, IMPLEMENTED + tested): `.dk/dkify.sqlite` per-repo
   SoT for runs/mesh/work/scorecard; `dkify store` + `dkify models` CLIs; mesh
   `on-sqlite` backend; ledger → sqlite write-through; distributor `--plan-first`
   + `routes.planner: plan-premium`; doctor DK046; store schema in wheel + scaffold;
   gitignore rules; init/upgrade create the DB + `store:` config block; docs
   (store.md/mesh.md/telemetry.md); `tests/test_store.py` (11), test_init/gitignore/
   doctor/distributor updates. Includes the distributor positional-task fix (verified).
   **IN — this is the PR.**
2. **Conductor-finalization planning** (D013–D018; 002 spec/plan/tasks/graph, plans,
   tags). Code for G1–G6 is NOT in the tree — decisions recorded, feature not shipped.
   **EXCLUDE** (belongs to the separate 002 feature).
3. **Scaffold/config surface**: `.dk/config.yaml` store+telemetry blocks, `Makefile`
   (manifest-tracked), `uv.lock` (untracked, pre-existing; used by local uv),
   `.dk/store/schema.sql` (human copy). **IN** (scaffold files that belong with the
   feature).

## Gaps found + fixed during review

- **Upgrade idempotence bug**: `init_store` wrote `.dk/store/schema.sql` unconditionally
  → second `dkify upgrade` changed mtime → `test_a_second_upgrade_writes_nothing`
  failed. **Fixed** (write only on content change); verified.
- **PR #50 gap**: `.dk/commands/dk.conductor.md` was never committed (main's manifest
  expects 8 conductor entries, only 6 on disk; `dkify check` flagged
  `.goose/recipes/dk.conductor.yaml`). Include it here so main's scaffold is complete.
- **Manifest not reconciled**: `dkify upgrade` rewrote `.dk/manifest.json` with 130
  agent-file entries (aligned to main after #50) but store files are absent. Reconcile
  via the applied `upgrade` (keeps manifest in sync with templates).

## Steps

1. Branch `feat/local-sqlite-store` off main (HEAD==main).
2. Stage ONLY the IN set (explicit paths; exclude 002 spec/plans/graph/tags-memory).
3. Commit with Dkify attribution + trailer.
4. Push, open PR (one, "local sqlite store + scaffold fixes"), CI must pass (it runs
   the full suite, which is green after my fix — verified locally).
5. Request/await CI → merge squash → delete branch → sync main.

## Verification gates

- Full suite local is green (1590 passed; my fix resolves the 1 failure).
- `dkify check` clean; `dkify upgrade --check` → up to date after merge.
- One PR, one commit, no 002/dk.state planning artifacts in it.