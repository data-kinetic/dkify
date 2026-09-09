# Plan — local SQLite store for telemetry, mesh, and model scorecards (2026-09-08)

## Goal

Add a per-repo SQLite store as the source of truth for telemetry (runs, remaining
work, errors) and mesh coordination, ship its schema through `dkify upgrade`,
expose it on the tailnet with `tailscale serve`, and teach the distributor to plan
on a high-capacity OpenRouter model, delegate to cheaper workers, and write a
weekly model scorecard into that same DB.

## Decisions

- **Topology:** one sqlite per scaffolded repo (`.dk/dkify.sqlite`). Live data
  stays in that repo. Other machines on the tailnet query **this** repo over
  Tailscale. Schema (not data) is what `dkify upgrade` broadcasts.
- **Source of truth:** sqlite. File export is optional archive. `on-git` remains
  a valid mesh mode; `on-sqlite` is a new option.
- **Weekly review:** local scheduler (launchd on Darwin; systemd documented for
  Linux), not GitHub Actions.
- **No new PyPI deps.** stdlib `sqlite3` + `http.server`. No Funnel. No binary
  `.db` in templates.

## Constraints from research

- Mesh today is machine-global (`~/.dk-mesh/`). `on-sqlite` is *this checkout's*
  mesh, not a drop-in for the home-dir coordinator.
- Two telemetry writers (`.dk/runs/` and `.dk/telemetry/runs/`) both ingest into
  sqlite.
- `dkify upgrades scan` is report-only; broadcast is per-checkout `dkify upgrade`.
- Planner aliases live in `distributor.yaml`, not `.dk/models.yaml`.
- Init `--mesh-mode` must offer `on-sqlite` alongside the runtime resolver.
- Sqlite `runs` / `work_items` accept `deferred` / `rejected` / `blockers` strings.

## Implementation order

1. Schema, migrations, sqlite Ledger as source of truth, GITIGNORE + init/upgrade.
2. `work_items` + `events` from tasks.md, stage-status, run outcomes/errors.
3. `SqliteBackend` + `mesh.mode: on-sqlite`; keep `on-git` / `on-http`.
4. `dkify store serve` on localhost; `--tailscale` wraps `tailscale serve`.
5. `plan-premium` OpenRouter alias + `dkd --plan-first` then lesser workers.
6. `dkify models review` / `schedule`; scorecard SQL; leaderboard reads sqlite.
7. Docs: `docs/tech/store.md`, telemetry.md, mesh.md; memory stack/decisions.

## Verification

- Unit tests: migrate on empty dir; MeshBackend parity; redact on HTTP; planner
  writes markers without calling workers.
- `dkify store init` in a tmp scaffold; `dkify upgrade` on a repo without the DB
  creates it.
- `tailscale serve` smoke only when `tailscale` is installed; skip in CI.
- Bench review: `--dry-run` lists new models; live review is opt-in (`markers: live`).

## Non-goals

- OTLP egress stays off (dk-alchemy#1597).
- Carbon `on-http` and shared GitHub `on-git` stay as options.
- No Litestream/replication.
- Do not commit the populated DB.
- Do not silently migrate this dogfood repo off `on-git`.
