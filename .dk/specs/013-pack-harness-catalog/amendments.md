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

---

## A003 — Plugins are integrations, harnesses are tooling; marketplaces by visibility (2026-09-27)

**Amends:** D001, D003, D005, D013, D015, D016 and NFR-002.

**Status of the amendment:** accepted by the owner, 2026-09-25 (proposal v3, all seven
decisions) and 2026-09-27 (the split below). Nothing in this kit is implemented; 0/64 tasks
were done when it was accepted, so amending costs nothing.

**Source:** [plugins-and-app-harnesses.md](../../plans/plugins-and-app-harnesses.md) (v3) and
[2026-09-27-plugin-harness-split.md](../../plans/2026-09-27-plugin-harness-split.md).

### Vocabulary (replaces D001's "a pack is the domain harness")

- **Plugin**: a versioned integration with one external system (API, MCP server or CLI,
  plus its credentials). It knows nothing about a line of work.
- **Harness**: agent tooling for an app or a line of work (skills, CLI, gates, rules),
  declared by `harness.yaml`. It names the plugins it needs in `requires.plugins`. Two
  kinds: **repo-local** (`harness/<name>/` in the app repo, owner `app:<name>`) and
  **marketplace** (pinned, rendered into the consumer, owner `harness:<name>`).
- **Marketplace**: a git repo that indexes plugins and harnesses and declares
  `visibility: public | private` plus an optional `scope: customer:<slug>`.
- **Pack**: retired as a word. `pack add` and the sibling `.dk-<slug>/` layout are removed
  in 4.0.0 (already in the deprecation register).

### Decisions amended

| Decision | Was | Now |
|---|---|---|
| D001 | a pack is the domain harness | a harness is the domain tooling; a plugin is an integration; packs are retired |
| D003 | extend `dk.pack.v1`, never create `dk.harness.v1` | `dk.app-harness.v1` (harness) and an evolved plugin manifest replace `dk.pack.v1` |
| D005 | Agent Plugins 1.0 generated from `pack.yaml` | dkify renders harnesses and plugins to every configured agent; a Claude-native `.claude-plugin/marketplace.json` is generated later where cheap |
| D013 | packs migrate in waves inside the wheel | packs leave the wheel: `connectors` splits into the `hubspot` and `google` plugins; `cf`, `cap`, `gtm`, `pitch`, `ops`, `kw` and `ci` become harnesses in the private marketplace; `plaid` splits out of `cf` |
| D015 | visibility `shared \| private \| community` per registration | visibility belongs to the **source** (`public \| private`, optional `customer:` scope), never to an entry; git access control is the enforcement |
| D016 | community slugs and `runtime_policy` | superseded by D015's replacement and the same-source leak rule |
| NFR-002 | no second Python venv | a plugin or harness CLI runs in its own pinned environment by subprocess plus JSON; it is never imported and never uses `.dk/.venv` |

### Owner rulings, 2026-09-27

- Plane is a **plugin** (`plane`), with `dk-business` as `plane.business`.
- `connectors` splits into the `hubspot` and `google` plugins.
- All plugins and harnesses are **private** for now, including `ci`. The only configured
  source is `data-kinetic/dkify-marketplace-private`.
- The **public** path is fully wired and tested against a fixture marketplace, and
  `data-kinetic/dkify-plugins` exists as an empty public source.
- Packs become marketplace harnesses in the private source (3.4) instead of being
  ejected into owning repos (3.5+). `eject` remains for forking.

### Consequences for this kit

The catalog (`/v1/catalog`, per A001) indexes plugins and harnesses from configured
marketplaces, not packs from the wheel. The Carbon registration store
(`/orgs/:orgId/plugins`, `dk.plugin.registration.v1`) must refuse a private or
customer-scoped entry from any other source, which makes it a cross-repo change with
Carbon. A002's sequencing still stands.

