# Telemetry Rollout — Cross-Repo Coordination & Dependency Map

> **Status**: dkify-side of phase-7 telemetry is **shipped and tested** (feature
> `001-phase7-telemetry`, 5 stages, 28 tasks, PRs #29/#30/#34/#35/#36 — full suite
> **1565 passed, 11 skipped**). The remaining work (dkify#42) is the **flip-on** — and
> every flip-on gate sits on an **external deliverable** in another repo, coordinated
> through the DK mesh (tag `dk`).
>
> This document is the single source of truth for *what is left*, *who owns it*, and
> *what each piece depends on* — kept current against the mesh and live probes.

---

## 1. What is already done (dkify side)

The exporter is complete and verified, but **inert by design** — nothing egresses until
consent + a live sink are proven:

| Module | Role | Status |
|---|---|---|
| `src/dkify/telemetry/project.py` | `scrub_run()` total-whitelist projection + `spans_from_run()` | ✅ shipped + tested |
| `src/dkify/telemetry/consent.py` | three-key gate + `DK_TELEMETRY=0` kill switch | ✅ shipped + tested |
| `src/dkify/telemetry/exporter.py` | command-end hook: consent → scrub → validate → outbox → detached flush | ✅ shipped + tested |
| `src/dkify/telemetry/outbox.py` | durable outbox, backoff `1m→5m→30m→2h→12h`, 8 attempts, dead-letter | ✅ shipped + tested |
| `src/dkify/telemetry/flush.py` | detached delivery loop, journal, honours consent + probe gates | ✅ shipped + tested |
| `src/dkify/telemetry/journal.py` | `sent.jsonl` append-only + `payload_sha256` + audit re-render | ✅ shipped + tested |
| `src/dkify/telemetry/events.py` | harness delivery, probe-gated (FR-017/SC-012) | ✅ shipped, **inert until probe flips** |
| `src/dkify/telemetry/validate.py` | hand-rolled schema guard (no runtime `jsonschema`) | ✅ shipped + tested |
| `src/dkify/telemetry/{remote,spans}.py` | `remote_hash`, OTLP span derivation | ✅ shipped + tested |
| `src/dkify/auth.py` | `~/.dk/credentials.json` — Clerk profile + `otlp` basic-auth namespace | ✅ shipped + tested |
| CLI | `telemetry enable|preview|audit|flush|status` | ✅ shipped + tested |

Consent is **disabled by default** in this repo: `telemetry.enabled: false`, `org_id:
null`, `otlp.enabled: false`, `events.enabled: false` — verified against config.

---

## 2. The remaining work — dkify#42

Tracked at [dkify#42](https://github.com/data-kinetic/dkify/issues/42). Four items:

1. **Wire the harness delivery** — once the route answers 401 (not 404), `events.py`'s
   `harness_ready()` flips and harness items stop being deferred (SC-012).
2. **Flip on OTLP consent** — once per-org ingest tenancy exists; `telemetry.otlp.enabled`
   default → `true`, migration path for existing projects.
3. **Live acceptance** — real credentials + a real local run's trace in Grafana under the
   right tenant and no other (checklist Environment Prerequisites).
4. **Close out** — update `doctor.py` `DK045`, drop the "gated on #1597" caveats in
   `docs/telemetry.md` + `contracts/otlp-spans.md`, record the decision, close dkify#13.

---

## 3. Dependency map — the external gates

Verified **live** against GitHub, the DK mesh (tag `dk`), and direct API probes on
2026-09-07.

| dkify#42 step | Depends on | Live-verified state | Vetted location | Open? |
|---|---|---|---|---|
| Wire harness delivery | `POST /orgs/:orgId/harness/runs` answering **401 not 404** | **404** (re-probed 2026-09-07: bogus bearer + `{}` → 404) → `events.py` stays inert | [monorepo#69](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/69) — refiled from the now-archived `data-kinetic/carbon#1` | ✅ OPEN |
| Flip on OTLP consent | per-org tenancy at `otlp.datakinetic.com` | no per-org partition | [dk-alchemy#1705](https://github.com/data-kinetic/dk-alchemy/issues/1705) | ✅ OPEN |
| (background) | original single-tenant finding | single shared credential/tenant | [dk-alchemy#1597](https://github.com/data-kinetic/dk-alchemy/issues/1597) | ✅ OPEN |
| Live acceptance | real credentials | none — no `~/.dk/credentials.json`, no `DK_API_TOKEN`, **and none obtainable**: the product API has no machine-to-machine auth yet | [monorepo#65](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/65) | ✅ OPEN |
| API reachability | — | **200 ok** | `api.datakinetic.com/health` | ✅ |

**No dkify-side gate is currently unblocked.** All flip-on work sits on those external
deliverables + provisioned credentials.

---

## 4. The DK mesh program (tag `dk`) — what is moving

The mesh shows the **multi-tenancy leverage program** is actively progressing, but it
progresses the *platform* side, not dkify's own ingest gates:

| Peer | Branch / stage (2026-09-07) | Notes |
|---|---|---|
| **carbon** (rev 9) | `feature/007-tenancy-leverage` — "A17 prod flip live; rls-check fix committed; staging flip gated on platform pooler sync" | Renamed from `dk-os` (and before that `dk-web`) on 2026-09-07 — see the mesh decision under tag `dk`. A17 executed in prod; PgBouncer rejected `statement_timeout` on the rls-role health check, fixed to `query_timeout` (9ee9e57) |
| **dk-alchemy** (rev 3) | `feature/carbon-consumer-enrollment` — "A17 executed, A1 in review, A2 decided" | **#1706 MERGED** (pooler placement), A1 in review, **A2 decided as D-MT-01** |
| **dkify** (rev 1) | `main` — "mesh join" | joined fresh; nothing flags dkify |

### Handoff — `2026-09-07-carbon-to-dk-alchemy-multitenancy-leverage-platform-asks` (OPEN)

Three asks, two merged / decided:

- **A17 — Pooler placement**: **executed** — dk-alchemy#1706 moved the CNPG Pooler into
  `k8s/infrastructure/carbon-postgres` (transaction-mode pooling preserved, extra
  NetworkPolicy added). `MERGED`. carbon flips the DSN after rollout.
- **A1 — carbon enrollment**: **in review** — registry row (status `unknown`, per audit
  contract) + consumer-enrollment/coupling checks wired (carbon#67 closed).
- **A2 — telemetry multi-tenancy**: **decided (D-MT-01)** — the Tempo exporter is a plain
  OTLP passthrough, so **`org` on spans needs no platform change**; it is live the moment
  the sender emits it. The metrics/logs label processor was deliberately **not** landed
  (no local Alloy binary / no CI River validation) — backend multi-tenancy stays gated on
  four live-cluster checks (plan 2026-09-01 §5).

**DoD for the handoff**: A1 green in carbon CI → then it can close.

### Adjacent live findings (relevant to RLS/R1/R2)

- A real **42704 `unrecognized configuration parameter "app.current_tenant_id"`** fired in
  carbon-prod 2026-09-06 12:32:17Z — [monorepo#62](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/62) (one path hits RLS with no context).
- [monorepo#35](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/35) — the
  RLS tenant-context **500s** (autocommit drops `set_config LOCAL`) blocking ship-it.
- `carbon#NN` resolves to **`data-kinetic/data-kinetic-carbon-monorepo`** — unambiguously,
  as of 2026-09-07. That repo is now also the project's mesh identity (`carbon`), and the
  separate `data-kinetic/carbon` repo has been archived after its only issue was refiled
  as monorepo#69. Older records in this doc and in the mesh still say `dk-os`/`dk-web`;
  those are historical.

---

## 5. Why the mesh progress does not unblock dkify#42

This is the key coordination insight — D-MT-01 covers **carbon's** span emission:

- The decision "traces need no platform change; org-on-spans is the sender's job" is about
  **carbon emitting its own org** on its spans into the shared OTLP edge.
- dkify's span contract deliberately carries **no org attribute** — tenancy is enforced via
  the **credential** (`telemetry.otlp` basic-auth pair in `~/.dk/credentials.json`), per
  `contracts/otlp-spans.md`. So dkify's own ingest still needs the **sink-side partition**
  (dk-alchemy#1705): a shared single tenant + shared credential is exactly the hazard #1597
  names.
- **Reconciliation required**: dk-alchemy#1705's acceptance should be weighed against
  D-MT-01. If the trace path truly needs no platform change, the OTLP *ingest* flip for
  dkify may need less than a full tenancy partition — but until the credential story is
  per-org-safe, `otlp.enabled` stays `false`.

---

## 6. Critical path & next actions

```
monorepo#69 (harness route 404 → 401)   ← CRITICAL PATH — now filed, not yet scheduled
   └─> dkify#42 item 1 (wire events.py) + item 3 (live acceptance)
dk-alchemy#1705 (ingest tenancy, reconciled vs D-MT-01)
   └─> dkify#42 item 2 (flip OTLP default)
(credentials provisioning)
   └─> dkify#42 item 3 (live acceptance) once 1+2 land
```

1. **monorepo#69** is the true unblocker. Refiled 2026-09-07 from `data-kinetic/carbon#1`
   (wrong repo — now archived) onto the monorepo, where the route's sibling
   `apps/api/src/mesh/` already lives. Draft the route against
   `contracts/harness-runs-api.md` (ClerkGuard, `Idempotency-Key: run_id`,
   400/401/403/404/409 semantics). **Contract conflict resolved in dkify's favour**: the
   monorepo plan had drafted an upsert-on-`id` with no `Idempotency-Key`; since shipped
   `flush.py` treats 2xx-or-409 as delivered, #69 implements the header + 409.
2. **dk-alchemy#1705** — reconcile acceptance with D-MT-01; provision per-org-credential-safe
   ingest.
3. **Provision `~/.dk/credentials.json`** (Clerk profile + `otlp` namespace) — required for
   the live acceptance checklist, and itself blocked on **monorepo#65** (no machine-to-machine
   auth for the product API; three tasks already blocked on a human with a browser).
4. Re-run the harness probe (`curl` bogus bearer → expect **401**) before wiring `events.py`.

---

## 7. dkify pipeline stabilization (PR #46 + #47) — shipped 2026-09-07

The feature-002 rollout surfaced four pipeline defects that ARE now fixed and merged
(PR #46 `4f4801d`, PR #47 `1113596`; suite **1567 passed, 11 skipped** on main):

- **SEV-1 — rollback data loss**: a red gate's `git clean -fd` deleted the entire untracked
  feature 002 spec/plan/tasks/graph/memory. Now `rollback_scoped` reverts only a task's own
  files (keep-set protects `.dk/specs|graph|memory|plans|bugs|packs`) and `dk.auto`
  checkpoints pipeline artifacts after each phase (`67bf5d1`). Regression test added.
- **SEV-3 — ledger/tree mismatch**: T021–T030 were ticked `[x]` while work was absent
  (agents had deliberately stopped on the open G2 gate, B002–B011). Now `blocked`/`deferred`
  lands as **`deferred`** — no tick, no commit, parent ledger says `deferred`
  (`3929bdb`). T021–T030 re-ticked `⏸ deferred` on `feature/002-telemetry-flip-on`
  (`a3b96ac`).
- **Gates**: `implement.py` resolves the project venv (no more exit-127, issue #38);
  dkify's own `.dk/gates.yaml` uses pytest via `${DK_VENV}` and ships `gate-changed.sh`
  (`0e83e03`).
- **Budget**: SPEND caps → usage warnings, never a hard stop (only claude has a flag)
  (`0e83e03`); `dkify agents conformance` now runs in CI (`87d4b45`); goose session names
  carry the repo (`b1e18e3`).

**Tracking updates (2026-09-07)**:
- dk-alchemy **#1737** filed — reconcile #1705 against D-MT-01 (trace half already available);
  platform to confirm what still blocks the OTLP flip.
- carbon **#78** filed — set `org` on spans (carbon's sender-side half of D-MT-01 trace
  tenancy).
- dkify **#42** commented with the full cross-repo chain.

The flip-on (dkify#42) is unchanged: still gated on **monorepo#69** (G1), **#1705→#1737**
(G2), **monorepo#65** (G3).

---

## 8. Verification sources

- Mesh: `~/.dk-mesh/projects/dk/{carbon,dk-alchemy,dkify}.md`, handoff
  `~/.dk-mesh/handoffs/dk/open/2026-09-07-carbon-to-dk-alchemy-multitenancy-leverage-platform-asks.md`,
  decision `2026-09-07-carbon-is-the-mesh-identity-for-this-repo-was-dk-os-was-dk-web`
- Live probes: `curl api.datakinetic.com/health` → 200; harness route with bogus bearer →
  404
- GitHub: dkify#13/#42, dk-alchemy#1597/#1705/#1706,
  data-kinetic-carbon-monorepo#35/#62/#65/#67/#69 (`data-kinetic/carbon` archived)
- Contracts: `.dk/specs/001-phase7-telemetry/contracts/{harness-runs-api,otlp-spans,dk.run.v1-telemetry}.md`
- Checklist: `.dk/specs/001-phase7-telemetry/checklists/requirements.md` (Environment Prerequisites)

---

*Maintained by dkify coordination. Last updated 2026-09-07 (carbon rename + carbon#1 refile reconciled).*
