# Contract: Flip-on gates & live acceptance protocol (dkify#42)

> The dkify-side view of the three external gates every flip-on step sits on, and
> the contract the live-acceptance step must honor. **Spec**: FR-001..FR-011,
> US-1..US-5. **Owner**: dkify (this repo). **Consumers**:
> `src/dkify/telemetry/{events,probes,cli}.py`, `src/dkify/doctor.py`,
> `scripts/telemetry-live-acceptance`, the dkify#42 task gate.
> Source of truth for *live state*: `docs/telemetry-rollout-coordination.md`.

## 1. The three gates

Every flip-on step sits on a named external deliverable (FR-011). A step whose
gate is unproven **does not pass and does not silently skip** — it reports the
blocker and stops.

| # | Gate | Owner repo · issue | Probe / evidence | Live-verified state (2026-09-07) | Blocks |
|---|------|--------------------|------------------|----------------------------------|--------|
| G1 | Harness route `POST /orgs/:orgId/harness/runs` answers **401 not 404** | data-kinetic-carbon-monorepo · [monorepo#69](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/69) | unauthenticated probe with deliberately invalid bearer + `{}` body; **401** = route exists behind Clerk auth, **404** = absent, network error = fail closed | **404** → closed (re-probed 2026-09-07) | dkify#42 item 1 (wire harness), SC-001 |
| G2 | Per-org ingest tenancy at `otlp.datakinetic.com`, credential story per-org-safe | dk-alchemy · [dk-alchemy#1705](https://github.com/data-kinetic/dk-alchemy/issues/1705) (background: [#1597](https://github.com/data-kinetic/dk-alchemy/issues/1597)) | recorded acceptance of #1705 in `decisions.md` (reconciled against D-MT-01 — research R1). **Not** runtime-probable without G3 credentials | no per-org partition → closed | dkify#42 item 2 (flip OTLP default), FR-005 |
| G3 | Real credentials obtainable for a known org (Clerk profile + `otlp` namespace, or `DK_API_TOKEN`) | monorepo · [monorepo#65](https://github.com/data-kinetic/data-kinetic-carbon-monorepo/issues/65) (M2M auth) | `auth.load()` at acceptance time: both credential halves present and non-empty | **none obtainable** (no M2M auth) → closed | dkify#42 item 3 (live acceptance), SC-003 |

All three gates are **required** (US-5): two of three proven still means nothing
egresses on the third's account.

## 2. Verification protocol

### G1 — runtime, per flush pass

- `events.probe_harness_runs(endpoint, org_id)` POSTs the probe (fake token,
  `{}` body, 10 s timeout) and returns `ready = status not in (404, 0)`.
- Every probe is appended to `.dk/telemetry/probes.jsonl` (see
  `contracts/probes-journal.md`) with the status, the pass scope, and the
  delivered/deferred counts of the pass that consumed it (FR-001).
- SC-001 evidence: **401 on three consecutive checks**, then a real run's
  harness events appear in `sent.jsonl` within one retry cycle.
- On regression to 404: the next pass's probe records 404/`ready:false` and
  harness items resume deferral — no error, no loss, no re-send of anything
  already journaled (FR-004). A 409 (already delivered) stays treated as
  delivered (`flush._delivered`, FR-003) — never a duplicate sink record.

### G2 — recorded acceptance, reviewed flip

- The flip commit (M3) is merged **only after** #1705's acceptance — reconciled
  against D-MT-01 (research R1) — is recorded: decision `D013` in
  `decisions.md` naming the issue, the acceptance, and the verify date, plus the
  coordination map row flipped to `verified`.
- Doctor's DK045 and `telemetry status` describe live state after the flip; no
  "gated on #1597" phrasing may remain (FR-010 / SC-005).

### G3 — credential presence at acceptance time

- `verify-live` preflight: load credentials; missing either half → print
  `BLOCKED` with the named external blocker (monorepo#65) and **exit with a
  distinct non-zero outcome** (never 0, never a silent skip — FR-008/US-3).
- Provisioning that needs a human with a browser is a named blocker, not a
  workaround to fake.

## 3. Live acceptance procedure (`dkify telemetry verify-live`)

Performed when G1..G3 are each proven (evidence per gate above). Steps, each
with a named outcome:

1. **Preflight (G3)** — credentials present (`auth.load()` Clerk + `otlp`, or
   `DK_API_TOKEN`); consent enabled with an `org_id`. Missing → `BLOCKED:
   <named blocker>`.
2. **Run** — one real local run of a dkify command that writes a ledger record;
   note its `run_id` (the accepted trace's root).
3. **Flush** — run the normal delivery path (`dkify telemetry flush`, the same
   loop the exporter spawns detached); confirm the payload hash lands in
   `sent.jsonl`.
4. **Verify tenancy (SC-003)** — query the observability stack under the org
   credential for the run's trace: visible under the **target tenant**, and
   **absent from a second tenant's** query. Both assertions are the evidence.
5. **Outcome** — all green → `PASS` with trace id, tenant, and timestamps.
   Trace missing after a green flush → investigated as a **defect** (never
   forced through); credentials present but tenant partition unprovisioned →
   `BLOCKED: dk-alchemy#1705` (different named blocker, same contract).

The step is a `dk.plan`-gated, `live`-marked pytest suite (CI) plus the manual
runbook path for provisioned credentials; the observability query is a capped
poll (e.g. ≤ 5 min), and the whole step honors `DK_TELEMETRY=0` (a kill-switched
run is `BLOCKED`, not quietly verified).

## 4. Stale policy (SC-006)

Each gate row's `verify_date` is refreshed within `mesh.stale_days` (7,
`.dk/config.yaml`). A stale row is `pending` until re-verified; `dkify mesh
check` flags it. Re-verification of G1 is a probe run, G2 a re-read of the
recorded acceptance, G3 a credential presence check.

## 5. Non-goals

- This contract does **not** define the harness sink's own API (that is
  `001-phase7-telemetry/contracts/harness-runs-api.md`) or the OTLP span shape
  (`otlp-spans.md`); it consumes their ship-gates.
- It does not add sender-side org attributes to spans (research R1 — span
  contract unchanged).