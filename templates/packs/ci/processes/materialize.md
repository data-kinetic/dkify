# Process — `/ci.materialize` (publish the read model)

Read the computed analysis artifacts and project them into the shared Postgres read model as an
append-only snapshot the dashboard + Metabase serve. A value only propagates if re-derived at the layer
that produces it — verify in the **materialized output**, never the edited function. Read
`.dk/packs/ci/memory/principles.md` + `.dk/packs/ci/templates/data-dictionary.md` first.

## Prerequisites
- Shared Postgres up + the `ci` DB provisioned (`/ci.setup`). Falls back to SQLite if Postgres is down.
- Fresh analysis artifacts under `.dk/packs/ci/data/run/analysis/*` (from `/ci.run`; pins from `/ci.acquire`
  injected at the analysis layer).

## How it works
`materialize` reads the file artifacts in `analysis_out` and **upserts** the read model —
`ci.company` / `ci.molecule` / `ci.market` / `ci.competitor` / `ci.person` (+ risk / buyers / decks) —
into a new **append-only** snapshot. It does **not** re-run stages; it only projects what's on disk.

- **`is_live` is a hard floor.** A live-sized universe writes `is_live=true` (the snapshot the dashboard
  promotes); a run below the live-minimum (fixture / selftest) writes `is_live=false` under a separate
  run id, so it can NEVER clobber the live dashboard.
- **Idempotent per universe.** The run id is keyed on the universe hash; re-materializing identical
  targets refreshes that snapshot in place, a different universe yields a NEW snapshot (append-only).

## Steps
1. If stage ids were given (e.g. after `/ci.acquire` or `/ci.gaps` changed a pin), re-run them first:
   `python -m ci run <NN>` for each, honoring each stage's gate. `materialize` alone does NOT re-run
   stages — skipping this re-publishes the stale artifact.
2. `python -m ci materialize` → a new append-only snapshot.
3. Verify the snapshot recovered + reflects the change: row counts + the changed field(s) in the
   materialized output.
4. Report the snapshot id, target/row counts, the `is_live` flag, and the before/after of the field(s)
   you changed.

## Config keys
- `config.yaml: db` — the read-model connection (resolved from `~/.dk/services/services.yaml`; the
  password from `CI_DB_PASSWORD`).
- `config.yaml: paths.analysis_out` — the artifacts `materialize` reads.
- the live-minimum target floor — below it, a snapshot stays `is_live=false`.

## Failure handling
- **Wrong-DB silent mis-target.** Prefer the provisioned `ci` connection from `services.yaml`; a shared
  `DATABASE_URL` can point at an unrelated DB. If materialize seems to succeed but the dashboard doesn't
  change, confirm you wrote to the `ci` database.
- **No-op if the DB is unreachable.** Host-side materialize needs a reachable DSN; with none it logs a
  skip and returns 0 (a silent no-op, not an error) — bring shared Postgres up first.
- **A fixture/selftest snapshot will not become live.** A sub-threshold run stays `is_live=false`; if the
  dashboard didn't change, confirm your snapshot is the live one, not a fixture snapshot materialized by
  accident.
- **A pin won't move until regenerated.** A value that depends on an enrichment pin stays put until the
  pin is regenerated upstream (`/ci.acquire`/`/ci.gaps`) and its consuming stage re-run — verify in the
  materialized output, not the edited function.
