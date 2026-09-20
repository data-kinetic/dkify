# Improvements the catalog must not freeze

These are defects or gaps in today’s packs and runtime. Implementing
the catalog without fixing the ones marked **blocker** would encode
the bug as the platform.

---

## Blockers (fix in the same change set as the catalog)

### I-001 — `gtm` consumes `ci` without declaring it

**Evidence:** `gtm/commands/gtm.targets.md` +
`dk_runtime.connectors.customer_intelligence`.  
`gtm/pack.yaml` `requires.consumes` is empty.

**Fix:** `consumes: [ci]` + `ci.read_model` (addendum). Soft-fail
today becomes 412 when `gtm.targets` is run through `/v1/runs`.

### I-002 — Execution `COMMANDS` cannot name a pack verb

**Evidence:** `src/dkify/execution/contract.py` `COMMANDS` is five
`dk.*` values.

**Fix:** pack runs use `dk.pack.run.v1` and do not reuse that
allow-list **or** the allow-list is generated from installed packs.
Do not open it to arbitrary strings.

### I-003 — Command addendum is inferred for every shipped pack

Without FR-015, every command is `kind: deterministic` /
`network: none` by default. Then `ci.enrich` looks safe to cron.

**Fix:** fill addendum on `ci`, `cap`, `ops` before enabling
`capabilities.schedules`.

### I-004 — Carbon path collision in language

Docs and code comments say “harness runs” for telemetry. A new
engineer will add execution onto `POST /orgs/:orgId/harness/runs`.

**Fix:** vocabulary contract; code comments on the Carbon controller
pointing at this spec. No route reuse.

---

## Should-fix (same release if cheap)

### I-005 — `ci serve` mentioned, not a command

`runtime/ci/__main__.py` setup text says “next: `ci run all` then
`ci serve`.” There is no `ci.serve` in `pack.yaml`. The connector
defaults to `http://localhost:8000`.

**Fix:** either add `ci.serve` (`kind: serve`) that binds the three
GET paths, or drop the mention and document artifact fallback as the
v1 consume path. Do not leave a ghost port in the catalog.

### I-006 — `kw` has no `runtime.package`

Catalog will list it `runnable: false`. That is correct. Improvement:
either give `kw` a module or document it as skill-only so operators
do not file “catalog is broken.”

### I-007 — Plugin/skill drift is already possible

Per-agent render in `artifacts.py` is generated; a hand edit in
`.claude/commands/` can diverge. Export must read
`templates/packs/.../commands` (or the installed pack copy), not the
agent-specific file.

### I-008 — Soft consume for `cap`→`cf` needs a field

Without `consumes_required`, a naive 412 on any `consumes` edge
breaks `cap.run`. Add the command field in the addendum
implementation, not as an `if slug == "cap"` branch.

### I-009 — Shared venv is documented; packs still grow isolated ones

`ci.setup` skill already forbids `python3 -m venv` under `runtime/`.
Catalog `setup` should call `setup-runtime.sh`, not a pack-local
venv. Doctor already has related findings — keep them.

---

## Later (do not block v1)

### I-010 — SSE / UHP Responses compatibility

Poll + event cursor is enough. Add stream when a UI needs it.

### I-011 — Carbon as org-scoped proxy for `/v1/runs`

Local `dkify serve` first. Remote is a second product surface
(auth, RLS, abuse).

### I-012 — `pitch` / `cf` / `gtm` addendum fill

Wave 2 in [migration.md](migration.md). Same fields, no platform
change. One pack per PR.

### I-013 — `dk-customer-intelligence` vs `templates/packs/ci` drift

Private repo was 404 at research time. Treat the pack as canonical.
Add a periodic export check when auth exists.

### I-014 — Marketplace / third-party packs

**Amended.** An unvetted public marketplace is still out of scope.
The **visibility class** `community` is in scope: qualified slugs,
digest pin, default `skills_only`, org-only pointers (Q6).
First-party templates remain `shared` + `execute`. See
[plugin-registry.md](contracts/plugin-registry.md).

### I-015 — `ci.target` kind is mixed

End-to-end verb runs det + agentic steps. Catalog cannot express
“sometimes agentic.” Mark `agentic` (conservative) and
`schedule: none`.

### I-016 — Metabase password generation

`ci.dashboard` / `gtm.dashboard` generate admin passwords into
`.env.local`. Plugin export must never include that file (already
forbidden). Catalog should list `METABASE_ADMIN_PASSWORD` in
`requires.env` (ci already does).

### I-017 — MCP server is project-state, not pack verbs

`dkify.mcp` tools do not call `python -m ci`. v1 plugin skills point
at `/v1/runs` or the CLI. A later phase can add `ci_run` tools to
the MCP server. Do not block on it.

### I-018 — HarnessRouter custom-harness upload

CE can upload “custom harnesses” to Cloud. That is agent
configuration, not a `ci` DAG. Do not plan a sync.

---

## Improvements UHP suggested that we **should** take

| UHP idea | Apply as |
|---|---|
| Capability flags | `capabilities.*` on catalog |
| Distinct cancel vs fail | ledger `cancelled` |
| Derived plugin fields | generate, don’t edit |
| Export records omitted secrets | `missing_secrets` |
| Reserved `tools` ignored | `ignored_fields` |
| Deletion/cancel of in-flight | cancel then finished |
| No request-time widening | security contract |

## Improvements UHP suggested that we **should not** take in v1

| UHP idea | Why not |
|---|---|
| Responses `/v1/responses` | wrong unit for `python -m` |
| Session share URLs | decks are files |
| Per-session OS users | first-party packs |
| 74-check conformance | we are not a UHP server |
| `UHP-Version` header | we version `dk.catalog.v1` |
