# Implementation Plan — Pack Harness Catalog

**Date:** 2026-09-14  
**Spec:** [spec.md](spec.md)  
**Research:** [research.md](research.md)  
**Implementation home:** dkify (this repo is research only)

## Summary

Project `dk.pack.v1` into a catalog, a job API, and an Agent Plugins
export. Execute pack verbs through the existing ledger. Do not fork
HarnessRouter. Do not touch Carbon ingest.

**Technical approach:** additive validate.py fields; a filesystem
catalog builder; a loopback HTTP app next to `execution/server.py`;
plugin tree renderer next to `scaffold/artifacts.py`; first-wave
addendum on `ci` / `cap` / `ops`; `gtm.consumes: [ci]`.

## Technical context

| Dimension | Value |
|---|---|
| Language | Python ≥ 3.11 (dkify) |
| New runtime deps | **none** |
| Storage | pack.yaml, `.dk/runs/`, `.dk/schedules/` (phase 2), loopback server |
| Tests | pytest; fixture project with cap + stub ci |
| Bind | `127.0.0.1` |
| First wave | `ci`, `cap`, `ops` |

## Constitution

Honor dkify principles: simple, complete, senior; fail closed on
manifests; no speculative runner; no second venv; secrets never under
committed `.dk/`.

## Phases

### Phase 0 — Vocabulary and comments (dkify, half day)

- Point Carbon harness controller comments at “telemetry ingest, not
  execution.”
- Add `contracts/vocabulary.md` ideas to `dkify` docs index if one
  exists; otherwise a short `docs/pack-harness-catalog.md` that links
  back to this hydrogen spec.

**Gate:** grep for “harness/runs” in dkify/carbon comments is
unambiguous.

### Phase 1 — `dk.pack.v1` addendum (1–2 days)

- Extend `TOP_LEVEL`, `COMMAND_KEYS` in `packs/validate.py`.
- Rules from `contracts/dk.pack.v1-addendum.md`.
- Update `schemas.pack_schema()` / committed `schemas/dk.pack.v1.json`.
- Fill addendum on `ci`, `cap`, `ops`.
- `gtm.requires.consumes: [ci]` + `ci.read_model` (I-001 / FR-016).
- `consumes_required` on `cap.run` / `cap.scenarios` / `cap.setup`.

**Gate:** existing pack schema tests + new tests for kind/network/
read_model/consumes-requires-read_model. All shipped templates still
validate.

### Phase 2 — Catalog projection (1 day)

- `dkify.packs.catalog.project(project_root) -> dict`
- `GET /v1/catalog` and `GET /v1/catalog/{slug}` on a small loopback
  server (`dkify serve` or extend execution server — prefer a new
  module `dkify.catalog.http` so ARC auth rules do not leak).
- CLI: `dkify catalog` prints the same JSON (network-free).

**Gate:** SC-001 against a fixture with `ci`+`cap`.

### Phase 3 — Runs (2–3 days)

- `POST/GET /v1/runs`, cancel, artifacts
- argv: `.dk/.venv/bin/python -m <package> <verb> …`
- ledger `dk.run.v1` with `command=<slug>.<verb>`
- ignored_fields for `mcp`/`env`/`tools`
- 412 consumes / read_model / requires
- cancel → process group SIGTERM; outcome `cancelled`

**Gate:** SC-002 (`cap.run baseline`); SC-003 (`ci.run` fixtures +
cancel/resume); SC-005 (`pitch.deck` without gtm — may wait until
pitch addendum or use a fixture consumee).

Use a tiny fixture pack in tests rather than running the full `ci`
DAG in unit tests. One integration test may run `ci selftest` or a
single deterministic stage if cheap.

### Phase 4 — Plugin export (1 day)

- `dkify pack export-plugin <slug>`
- `GET /v1/packs/{slug}/plugin`
- Secret scan
- Skills from pack `commands/*.md`, not agent wrappers

**Gate:** SC-004 on `ci` export.

### Phase 5 — Schedules (1 day, P2)

- `.dk/schedules/*.yaml`
- `dkify schedule tick`
- `capabilities.schedules: true` only after this lands
- refuse agentic without `allow_agentic`

**Gate:** SC-006 with `ops.facts`.

### Phase 6 — Telemetry unchanged (check only)

- Existing ingest tests green (SC-007)
- A pack run with consent on produces a scrubbed payload whose
  `command` is `ci.run` (or fixture slug)

### Phase 7 — Docs and first-wave bootstrap

- Each first-wave `bootstrap.md` gains a “Catalog / API” section
  pointing at `/v1/runs` and the plugin export
- `new-harness-checklist.md` copied or linked from
  `templates/packs/README` if one is added

## Suggested dkify tree

```
src/dkify/
  packs/validate.py          # addendum
  packs/catalog.py           # NEW projection
  packrun/
    __init__.py
    dispatch.py              # start / poll / cancel
    plugin.py                # export
    schedule.py              # tick
    http.py                  # loopback API
  cli.py                     # catalog, serve, schedule, export-plugin
```

Do not put pack-run allow-lists inside `execution/contract.py`
unless phase 3 explicitly chooses to share the worker.

### Phase 8 — Plugin registry (after wave 1 packs)

Visibility `shared|private|community`, store `dkify|api`. See
[plugin-registry.md](contracts/plugin-registry.md) and tasks T090–T097.

Shipped templates auto-register `shared`/`first_party`. Do not build
the community execute path in the same PR as catalog v1.

## What this plan does not do

- Implement UHP
- Host HarnessRouter
- Change Carbon routes
- Rewrite `ci` domain logic
- Serve `/companies` from dkify (pack or artifacts remain the source)

## Order of proof

```
cap.run (no services)
    → catalog lists cap + ci
        → plugin export of cap (trivial skills)
            → ci.run fixtures + resume
                → gtm consumes declaration
                    → ops.facts schedule
                        → telemetry still green
```

## Open implementation choices (defaults)

| Choice | Default |
|---|---|
| HTTP framework | stdlib `ThreadingHTTPServer` like `execution/server.py` |
| Job store | ledger + a small sqlite for pid/seq, or reuse execution store with a different request schema |
| Split argv | `shlex.split` |
| Serve command | `dkify serve --catalog` on a non-3000 port (e.g. 8787) to avoid Metabase/HR collisions |
