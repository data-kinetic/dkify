# Carbon handoff — the carbon-owned slice of 001-pack-harness-catalog

**Created:** 2026-09-19
**Source kit:** `/Users/nick/hydrogen/.dk/specs/001-pack-harness-catalog` (34 files, 4,603 lines)
**Target repo:** `carbon` — `apps/api/`

---

## Read this first: the kit is NOT a carbon spec

The kit's implementation home is **dkify**, stated independently in four artifacts
(`README.md`, `plan.md`, `tasks.md` header, `memory/blockers.md` B001). Of the 98 tasks
T000–T097, **three** name carbon. The other ~95 name dkify paths (`packs/validate.py`,
`src/dkify/execution/`, `templates/packs/*`) and must not be routed here.

`contracts/vocabulary.md` is **normative** and carries a "Forbidden substitutions" list.
The two that bind this work:

> Do not say Carbon "runs a harness." Carbon **records** a run. Carbon **may store** plugin
> registrations at `/orgs/:orgId/plugins`.

> `POST /orgs/:orgId/harness/runs` — telemetry ingest ONLY.

Read `contracts/vocabulary.md` (72 lines) before writing any code. A PR that uses these
words differently is a spec bug.

---

## What carbon owns

| Task | Work | Size |
|---|---|---|
| **T094** | `apps/api/src/plugins/` — new module, org-scoped, RLS. **The real work.** | large |
| **T000** | Document `/harness/runs` as telemetry-only in controller/module comments | trivial |
| **T060** | Carbon ingest tests unchanged (SC-007) — regression guard, not new work | guard |
| T095–T097 | Carbon halves: community qualified slugs, promote+audit, secret scan on register | partial |

### T094 — the normative sketch

`contracts/plugin-registry.md` lines 280–340 is normative. Summary:

- **New module, NOT `apps/api/src/harness/`** — that stays ingest, untouched.
- Suggested path `apps/api/src/plugins/`.
- Routes: `GET|POST /orgs/:orgId/plugins`, `GET /orgs/:orgId/plugins/:pluginId`.

| Concern | Rule |
|---|---|
| Tenancy | `orgId` on every row; RLS + FORCE |
| Blob | digest-addressed; no secret files (reuse export scan on upload) |
| Idempotency | `Idempotency-Key`, or natural key `(orgId, qualified_slug, version)` |
| Promote | audit row; `trust` recast; never silent |
| Delete | unregister metadata; blob GC later; in-flight runs not cancelled unless asked |
| Scorecards | still ingest; a run may carry `plugin_id` in a **future** additive ledger field — NOT required in telemetry v1 |

### The record schema already exists

`schemas/dk.plugin.registration.v1.json` (64 lines) is committed in the kit and is the
shared contract. **Same record schema, two stores** (`dkify` filesystem and `api`/carbon).

> Do not give dkify and the API different visibility enums or different `plugin.json` shapes.

Enums to honour verbatim: `visibility: shared|private|community`, `store: dkify|api`,
`origin: template|project|overlay|upload|url|pull`, `trust: first_party|org|community`,
`runtime_policy: execute|skills_only|deny`.

### Security (additive, from the same contract)

- Community packages are third-party code. Do not run stdio MCP as an unsandboxed host
  process merely because it shipped in the zip.
- Secret scan on **every** register, **every** store.
- Community must not declare `requires.consumes` of a `private` plugin.
- Community must not gain `requires.services` against shared Postgres without org promote
  + `execute`.
- `first_party` trust only for slugs shipped in the dkify version pin.

---

## Sequencing — carbon is NOT blocked

`amendments.md` A002 says this kit is **third**, after dkify `009-config-state-authority`
and `010-runtime-split`. That ordering constrains the **dkify** tasks: they depend on the
typed config layer and the generated allow-list.

**The carbon slice does not.** T094 is an org-scoped CRUD + RLS module over a schema that
is already drafted. It shares no dependency with 009 or 010. So carbon work can proceed in
parallel with the dkify prerequisites rather than waiting behind them.

The one genuine coupling is the **record schema**, and it is already pinned by the committed
`dk.plugin.registration.v1.json`. Build against that file, and flag any divergence rather
than resolving it locally.

`amendments.md` A001 (2026-09-19) drops `/v1/runs` from the kit entirely — pack verbs execute
through `dkify.execution`. Carbon gains no run surface from this work. I-011 ("Carbon as
org-scoped proxy") is now the only remote story, and it is **not** in this slice.

---

## Out of scope for carbon

- Anything under `/v1/*` — that is dkify-local (`/v1/catalog` survives there; `/v1/runs` is dropped).
- Hosted execution. Q8 is answered: "Not in catalog v1; pull-to-dkify and run local."
- A public marketplace. I-014: out of scope; the `community` **visibility class** is in scope, org-only pointers.
- Touching `apps/api/src/harness/` beyond T000's comments.

---

## Suggested exit criteria

- `apps/api/src/plugins/` module lands: routes, Prisma model, RLS + FORCE policies, migration.
- Registrations validate against `dk.plugin.registration.v1.json`; enums identical to the kit's.
- Idempotency proven by test on `(orgId, qualified_slug, version)`.
- Promote writes an audit row.
- Secret scan runs on register.
- **`apps/api/src/harness/` untouched except T000 comments; ingest tests unchanged (T060).**
- PR open against carbon main. Not merged.

## Open questions — surface, do not decide

- Which spec number this takes in `carbon/.dk/specs/`.
- Whether the carbon module ships before dkify T090–T093 land, given both stores share the schema.
- A001 is marked **proposed**, not accepted; its superseding decision is D206 in
  `dkify/.dk/specs/010-runtime-split/memory/decisions.md`.
