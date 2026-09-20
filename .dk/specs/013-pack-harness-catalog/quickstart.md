# Quickstart — reading and using this spec

## If you are about to adapt dkify

1. Read [contracts/vocabulary.md](contracts/vocabulary.md). If you
   still want to call Carbon ingest “the harness API,” stop.
2. Read [research.md](research.md) R1–R3 (UHP vs packs vs four
   harness words).
3. Read [spec.md](spec.md) US-1…US-4 and FR-001…FR-011.
4. Implement [plan.md](plan.md) phases 1→3 before plugins or cron.
5. Fill addendum on `ci`, `cap`, `ops` **before** turning on
   schedules (I-003).

## If you are refactoring an existing pack

1. Read [principles.md](principles.md) (P1–P13).
2. Find your slug in [migration.md](migration.md) and stay in that wave.
3. Follow the standard refactor steps; one pack per PR.
4. Tick [checklists/pack-ready.md](checklists/pack-ready.md) in the PR.
5. Do not rewrite domain logic in the same PR.

## If you are writing a new pack

Follow [examples/new-harness-checklist.md](examples/new-harness-checklist.md)
and the same principles. Do not add a FastAPI app.

## If you are comparing to HarnessRouter

Use [examples/uhp-mapping.md](examples/uhp-mapping.md). Steal the
job shape. Do not vendor the container.

## Local mental demo (after dkify implements this)

```bash
dkify catalog                              # dk.catalog.v1
dkify serve --catalog --port 8787

curl -s localhost:8787/v1/catalog | jq '.packs[].slug'

curl -s -X POST localhost:8787/v1/runs \
  -H 'content-type: application/json' \
  -d '{"schema":"dk.pack.run.v1","pack":"cap","command":"cap.run","arguments":"baseline"}'

dkify pack export-plugin ci --out /tmp/ci.plugin.zip
```

Until those commands exist in dkify, this repo is documentation
only.

## File map

```
.dk/specs/001-pack-harness-catalog/
  research.md
  spec.md
  plan.md
  principles.md
  migration.md
  data-model.md
  improvements.md
  tasks.md
  quickstart.md
  checklists/{requirements,pack-ready}.md
  memory/{context,decisions}.md
  contracts/
    vocabulary.md
    dk.pack.v1-addendum.md
    catalog-api.md
    runs-api.md
    plugin-export.md
    plugin-registry.md
    read-model.md
    schedule.md
    security.md
  schemas/
    dk.catalog.v1.json
    dk.pack.run.v1.json
    dk.plugin.registration.v1.json
  examples/
    uhp-mapping.md
    ci-customer-intelligence.md
    cap-and-ops.md
    new-harness-checklist.md
    plugin-visibility.md
```
