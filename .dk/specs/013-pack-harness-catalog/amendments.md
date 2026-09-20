# Amendments — 001-pack-harness-catalog

Changes to locked decisions, made after the kit was written. Each names the
decision it amends, the evidence, and where the replacement lives.

---

## A001 — D011 is amended: no third run surface (2026-09-19)

**Amends:** D011 — "New HTTP execution lives at `/v1/catalog` and `/v1/runs`,
never on Carbon ingest."

**Status of the amendment:** proposed. Superseding decision is D206 in
`dkify/.dk/specs/010-runtime-split/memory/decisions.md`.

### What D011 got right, and keeps

The prohibition. `POST /orgs/:orgId/harness/runs` is telemetry ingest.
Re-verified 2026-09-19 against `carbon/apps/api/src/harness/harness.controller.ts`:
the controller exposes exactly `POST runs` (described in its own
`@ApiOperation` as "Ingest one scrubbed dk.run.v1 harness record") and
`GET scorecards`. D001 and I-004 stand unchanged.

### What it got wrong

D011 reads as though the choice were "Carbon ingest, or a new app." There is a
third option it does not consider, because the kit's `memory/context.md` records
the executor only as a limitation ("`COMMANDS` is only
`dk.specify|clarify|plan|tasks|implement`") rather than as a candidate.

Carbon already has a run plane that is not the harness route. Verified
2026-09-19 from the controllers (checkout `3ca8e94`):

```
POST   /orgs/:orgId/runs/dispatch
GET    /orgs/:orgId/runs/:runId
GET    /orgs/:orgId/runs/:runId/events[/stream]
PATCH  /orgs/:orgId/runs/:runId/cancel
POST   /orgs/:orgId/briefs/:id/dispatch
GET    /orgs/:orgId/projects/:projectId/jobs
       /orgs/:orgId/work-items/:id/runs[/:runId[/logs|/cancel]]
```

And dkify already has an executor with admission control, 429/507/409
semantics, watchdogs, credential isolation and exclusive ledger ownership
(`docs/user-guide/arc-worker.md`, `POST|GET|DELETE /executions/{internalRunId}/{attempt}`).

So `/v1/runs` would be the **third** run surface, not the first. The kit's own
I-002 already gestures at the alternative — "the allow-list is generated from
installed packs" — without following it to its conclusion.

### The amendment

- **`/v1/catalog` survives**, unchanged, as a read projection of `pack.yaml`.
  It is the part of D011 that has no existing equivalent.
- **`/v1/runs` is dropped.** Pack verbs execute through `dkify.execution`, whose
  `COMMANDS` is generated from the command catalog rather than being a literal
  set. This resolves I-002 as a platform change instead of a per-pack one.
- Everything downstream of "there is one run API over the existing ledger"
  (D004) is unaffected — that decision is upheld more directly by using the
  ledger's own executor than by fronting it with a second server.

### Consequences for this kit

| Artefact | Change |
|---|---|
| `contracts/runs-api.md` | retarget onto `/executions/{internalRunId}/{attempt}`; identity tuple becomes `(internalRunId, runId, orgId, attempt)` |
| `contracts/catalog-api.md` | unchanged |
| `contracts/schedule.md` | D009 unchanged — still metadata plus a wrapper; the wrapper now calls the executor |
| `improvements.md` I-002 | resolved by generation (D203), not by a parallel allow-list |
| `improvements.md` I-011 | "Carbon as org-scoped proxy" is now the *only* remote story, not a later alternative |
| `tasks.md` | the `/v1/runs` tasks become executor-widening tasks; ids stay stable |

---

## A002 — Sequencing: this kit is third, not first (2026-09-19)

**Amends:** no decision. Adds a prerequisite.

This kit assumes the configuration and state layer underneath it is sound. It is
not, and the catalog is itself another projection over that layer.

Measured 2026-09-19 against installed dkify 2.5.1:

- `.dk` holds **16** configuration files; `config.py` is 105 lines and owns one.
  **31** modules call `yaml.safe_load` directly.
- Nothing declares the *type* of a config value, so nothing can check one. A
  command rename broke `/dk-auto` in this very project and both `dkify check`
  (`120/120 checks passed`) and `dkify doctor` (`0 to fix`) passed clean.
- Task state is a checkbox in committed markdown; run state is git-ignored
  SQLite; the join is `ingest_work()`, called from two sites, both in
  `store/cli.py`. This kit's own **B001** records the symptom.

Build a catalog on that and the sprawl becomes load-bearing.

**Recommended order:**

1. `dkify/.dk/specs/009-config-state-authority` — one typed config layer, one
   task-state authority.
2. `dkify/.dk/specs/010-runtime-split` — one runner, an execution image, the
   generated allow-list this kit needs for I-002.
3. **This kit**, with A001 applied.

B001 and B002 are unaffected: the tasks here still name dkify paths, and
hydrogen still has no git. Per B001's own workaround, this kit is copied into
`dkify/.dk/specs/` when it is implemented — at which point it should take the
next free number there, since `001` is taken by `001-phase7-telemetry`.
