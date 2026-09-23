# Phase 0 — Research (telemetry-flip-on)

> Every unknown in the spec resolved to a decision before design. Three are true
> research questions (D-MT-01 reconciliation, live-acceptance scope, gate
> verification mechanics); the rest confirm that phase-7 shipped the machinery
> the flip needs and the flip adds no new runtime dependencies.

---

## R1 — D-MT-01 reconciliation: sender-side "org on spans" vs waiting for a partition

- **Decision**: dkify's span contract stays **org-free**; tenancy remains
  **credential-scoped** (the `telemetry.otlp` basic-auth pair from
  `~/.dk/credentials.json`). The FR-005 gate stays on dk-alchemy#1705's per-org
  **credential safety** — no sender-side org attribute is added to spans.
- **Rationale**: D-MT-01 ("traces need no platform change; org-on-spans is the
  sender's job") is about **carbon emitting its own org** into a shared edge. It
  does not translate to dkify: while the edge still holds **one shared basic-auth
  credential**, an org attribute on dkify spans would let any holder of that
  credential claim any org — precisely the shared-tenant hazard dk-alchemy#1597
  names. The credential is the tenancy mechanism in dkify's shipped contract
  (`contracts/otlp-spans.md`); what must land is per-org-safe credentials +
  edge authz (the #1705 acceptance). If #1705's reconciliation narrows the
  deliverable to "per-org credential provisioning + edge authz" (no full
  partition needed for the OTLP passthrough), dkify's flip waits on exactly that
  acceptance either way.
- **Alternatives considered**:
  1. *Add `dk.org` span attribute now, flip immediately* — rejected: no isolation
     gain while a shared credential exists; silently worsens the #1597 hazard and
     changes the span contract for zero security.
  2. *Wait for a full per-org partition at the sink (dk-alchemy#1705 as filed)* —
     chosen. The flip merges when the acceptance proves per-org-credential
     safety, reconciled against D-MT-01.

## R2 — Live-acceptance scope: harness-route e2e vs OTLP-edge CLI trace

- **Decision**: SC-003 is a **CLI run's trace via the OTLP edge**
  (`otlp.datakinetic.com`) under the org credential. A harness-route e2e trace is
  **not** required for SC-003; harness delivery is separately proven by
  sent-journal appearance (SC-001) once monorepo#69 lands.
- **Rationale**: the tenancy gate (FR-005/FR-009) is about the **OTLP ingest
  edge** — that is the edge that must be proven tenant-isolated. The harness
  route is a different sink (org scoping via `:orgId` in the path) and its 401
  flips on a different external deliverable; coupling the tenancy proof to it
  would delay SC-003 on monorepo#69 for no reason and would not strengthen the
  tenancy claim. This de-risks the critical path: tenancy proof is not blocked by
  the harness route.
- **Alternatives considered**:
  1. *Require an end-to-end trace through the harness route* — rejected: conjoins
     two independent gates; SC-003 would wait on monorepo#69 even after tenancy
     is proven.
  2. *No live acceptance, unit tests only* — rejected by spec FR-008/SC-003: the
     flip must be verified end-to-end against the real sink, not only in mock.

## R3 — Gate verification mechanics (how each gate is proven and recorded)

- **Decision**: three gates, three mechanisms — no invented machinery:

  | Gate | dkify#42 step | Owner repo · issue | Verification mechanism |
  |------|---------------|--------------------|------------------------|
  | G1 — harness route answers 401 not 404 | 1 wire harness | data-kinetic-carbon-monorepo · monorepo#69 | **Runtime probe** (shipped `events.py`) + new append-only probe journal `.dk/telemetry/probes.jsonl` recording each flush pass's probe (FR-001, US-5) |
  | G2 — per-org ingest tenancy + per-org-safe credentials | 2 flip OTLP default | dk-alchemy · dk-alchemy#1705 (background #1597) | **Reviewed code change** — the flip commit (default block, `enable`, doctor, docs) lands only when #1705's acceptance is recorded in `decisions.md` + the coordination map. No runtime probe: per-org tenancy cannot be machine-verified without the credentials G3 gates on |
  | G3 — real credentials obtainable | 3 live acceptance | monorepo · monorepo#65 (M2M auth) | **Runtime credential check** in the acceptance step (`auth.load()` Clerk profile + `otlp` namespace, or `DK_API_TOKEN`); absent → report the named blocker, exit blocked — never pass, never silent skip (FR-008) |

- **Rationale**: each mechanism matches what the gate can honestly prove. The
  harness route is safely probed at runtime with a fake token (no mutation,
  `[NOLOG]`). Tenancy is a property of the *sink*, not of dkify's machine — the
  truthful proof is the external acceptance record, and the flip is the
  repository's reviewed acknowledgment of it (FR-011: "a reviewer can tell at a
  glance whether a flip is genuinely unblocked"). Credentials are a local,
  checkable fact. A runtime tenancy constant or a machine-readable gate cache
  would either duplicate the decision record or pretend a local file can prove a
  sink property — both worse than the truth they replace.
- **Stale policy**: the coordination map is re-verified within `mesh.stale_days`
  (7, `.dk/config.yaml`) — SC-006; `dkify mesh check` flags stale entries.
- **Alternatives considered**:
  1. *Runtime OTLP-tenancy probe with real credentials* — rejected: requires the
     very credentials G3 gates on; circular.
  2. *Machine-readable gate state file (`.dk/telemetry/gates.yaml`) committed
     with the flip* — rejected: `.dk/telemetry/` is machine-local and
     gitignored; a committed copy duplicates `docs/telemetry-rollout-coordination.md`
     (the spec's named source of truth) and `decisions.md`. Three artifacts
     saying the same thing is three chances to drift.
  3. *Flip on the coordination doc alone (no code change)* — rejected: FR-005
     requires behavior to change (default `otlp.enabled: true`), and behavior
     changes are code, reviewed and released.

## R4 — Flip mechanics and the migration (FR-005/006/007)

- **Decision**: the flip is a single reviewed change set: `default_telemetry_block()`
  ships `otlp.enabled: true`; `dkify telemetry enable` consents **both** sinks
  (otlp + events); doctor DK045 and `telemetry status` describe live state.
  Existing projects need **no data migration**: the config backfill
  (`_ensure_telemetry_block`) is merge-not-clobber, so an explicit
  `otlp.enabled: false` stays off, an enabled project's consent carries over
  unchanged, and nothing in the outbox or sent journal is touched — zero re-send,
  zero duplicate sink records. Flipping the *default* egresses nothing:
  `telemetry.enabled` and `org_id` still default false/null and `enable` still
  requires the typed org-id confirmation (three-key gate, FR-007);
  `DK_TELEMETRY=0` still wins.
- **Rationale**: the phase-7 architecture was built partition-independent exactly
  so the flip is configuration-plus-consent, not a migration. Inventing a data
  migration where merge-not-clobber already does the job would be the 
  unasked complexity the principles forbid.
- **Alternatives considered**:
  1. *A one-shot migration rewriting every `.dk/config.yaml`* — rejected: `enable`
     and the backfill already store the consent keys; a migration would touch
     files needlessly and risk clobbering a user's explicit choice.
  2. *Flip only the default, leave `enable` events-only* — rejected: a project
     that consents after the flip would silently not get OTLP, recreating the
     "user enabled telemetry and sees OTLP silent" confusion doctor exists to
     kill.

## R5 — Dependencies, storage, testing (confirmation, no new choices)

- **No new runtime dependencies**: probe journal and gate logic are stdlib
  (`urllib`, `json`, `pathlib`) exactly like phase 7. Validation stays
  hand-rolled (`probes.py` checker mirroring `validate.py`) — no new JSON Schema
  file, no drift-gate surface; the sent journal sets the precedent (audit
  artifacts are versioned by contract doc + tests, not by `schemas/`).
- **Storage**: `.dk/telemetry/probes.jsonl` joins the existing machine-local
  telemetry dir (already gitignored via `.gitignore:29`); append-with-flush,
  atomic-rename pattern from `journal.py`.
- **Testing**: pytest CliRunner black-box; the shipped seams (`transport`,
  `harness_probe`) stub every network touch; `live`-marked suite for the
  verify-live step (precedent in stack.md "markers: live").