# What dkify owes the stack next

**Status:** proposed — 2.0.0 shipped; nothing here started
**Created:** 2026-09-01
**Scope:** turn the exported contracts into something consumed, unblock phase 7, and fix
what the 31 August validation found pointing at nothing.
**Companions:** carbon `docs/stack-readiness.md`,
carbon `.dk/plans/2026-09-01-dkify-2-migration.md`,
dk-alchemy `.dk/plans/2026-09-01-carbon-rollout-and-tenancy-verification.md`.

---

## 0. Where 2.0.0 left things

Shipped in #22/#23: `dk.pack.v1`, `dk.run.v1`, `dk.mesh.v1` exported as drift-gated JSON
Schema under `schemas/`, shipping in the wheel at `dkify/schemas/exported/`; README covering
upgrade, reinit and carbon sign-in.

**The export has no consumer yet.** That is the gap: a contract nobody validates against is
a contract only in principle.

## 1. Make the schemas load-bearing

The point of exporting was that carbon and a conformance harness could validate without
importing Python. Nothing does yet.

- **carbon stores mesh records** (`MeshProject`/`MeshStatus`/`MeshHandoff`/`MeshResponse`/
  `MeshDecision`, six tables) and will store `HarnessRun`. Its 13 mesh routes accept and
  emit `dk.mesh.v1` shapes. Validating request/response bodies against
  `dk.mesh.v1.json` would make the carbon↔dkify seam checked on both sides rather than
  asserted on one.
- **`dk.run.v1` is the phase-7 payload.** Whatever the exporter sends should validate
  against the committed schema before it leaves the machine.

Worth carrying over: the reason those tests caught two real defects is that they validate
**real `to_dict()` output**, not a hand-written example. `MeshHandoff.frm` serialising as
`from`, and `connectors/pack.yaml` giving `runtime.tests` a mapping where the others give a
string, would both have been invisible to a fixture written alongside the schema.

## 2. `docs/telemetry.md` — the anchor problem

The 31 August validation found that **`docs/telemetry.md` does not exist in carbon** — no
file, no git history — so carbon's readiness doc anchors its phase-7 trap to a document that
is not there. The file lives here. Either carbon's reference is repointed at this repo, or
the relevant part is copied across; leaving a live warning pointing at nothing is the same
class of defect as a gate that never runs.

## 3. The span-mapping trap — fix the doc before writing the projection

`docs/telemetry.md`'s event→span mapping was written against the **vendored distributor's**
recorder, not the core ledger. Two vocabularies exist:

| Source | Events |
| --- | --- |
| core ledger (`src/dkify/ledger`) — used by `auto`/`implement`/`swarm` | `run_start`, `run_end`, `exception`, `timeout` |
| vendored distributor (`templates/scaffold-distributor/src/dkd`) | `turn_start`, `assistant_delta`, `gate_start`, `commit`, `reviewer_*`, … |

Neither emits `tool_call`; neither emits `gate_end`. A projection built to the current
document produces **root spans and nothing else for every core-ledger run — and looks like
it worked**, which is the worst failure mode available. Project `dk.gate` spans from
`Run.gates` (`GateResult`: name, command, exit_code, elapsed_ms), not from transcript
events, and correct the table in the same change.

Independently confirmed against carbon: it emits none of those event names either —
`run-queue.service.ts` emits only `stage`, `verdict`, `error`.

## 4. Phase 7 is blocked, and on what exactly

`src/dkify/telemetry/` does not exist. `DK_TELEMETRY` appears only in prose. The blocker is
not dkify's: `otlp.datakinetic.com` is a **single shared tenant with one credential**, so
every sender can be read alongside every other. Partitioning that ingest is
dk-alchemy's §5, gated by four live-cluster unknowns — most sharply whether the deployed
Alloy's `otelcol.receiver.otlp` supports `include_metadata` at all.

### 4a. The four §5 unknowns are answered (2026-09-01, live-cluster)

dk-alchemy's §5 was executed against the live cluster; every one of the four unknowns is
now resolved, so the feasibility question is closed — what remains is implementing the
partition (#1597), not deciding whether it is possible.

1. **In-cluster Traefik is 3.6.10** (rancher/mirrored-library-traefik:3.6.10) — supports
   `headerField` on CRD BasicAuth middleware, so the identity reconciliation in
   handover §3.1 works.
2. **The live OTLP route is the Alloy base, not the edge.** The route actually traversed is
   `k8s/infrastructure/alloy/base/ingressroute.yaml` (`alloy-otlp`, in-cluster Traefik);
   `k8s/edge/routes/base/otlp.yaml` is a retired duplicate nothing has used since the
   2026-07-24 flatten. `removeHeader: true` + the same basicAuth are on the live route, so
   `headerField: X-Auth-User` must be added there (handover §3.1 pointed at the dead file).
3. **Middleware order (live)** = `otlp-rate-limit` → `otlp-buffering` → `otlp-basic-auth`.
   A per-tenant routing/headers hop slots after basicAuth.
4. **`include_metadata = true` is accepted** by the deployed Alloy v1.1.0: verified by
   evaluating an `otelcol.receiver.otlp { http { include_metadata = true } }` config on the
   running binary. The exporters' static-header limitation for outbound tenant stamping
   still stands (handover §3.2 option A/B decision remains), i.e. Alloy can *read* request
   metadata but a pre-3.x-style dynamic *outbound* header is not driven by an attributes
   processor.

**Consequence for this repo:** the `src/dkify/telemetry/` work does not itself depend on the
partition landing — the exporter sends OTLP to whatever endpoint with whatever credential
the install is configured with. The partition only changes which tenant header the ingest
carries (a dk-alchemy #1597 concern). Steps 1–3 of the build order below are pure and
network-free and can start now; only shipping to the shared `otlp.datakinetic.com` credential
awaits the partition. Update the blocker phrasing accordingly if you pick this up.

## Phase-7 build order when unblocked, per the phase-7 handover:

1. The **pure projection** first, against fixtures, with no network near it.
2. The **whitelist test built from a real run record** containing a client path and a
   credential-shaped string. A test built from a synthetic record proves nothing about the
   fields you forgot.
3. `DK_TELEMETRY=0` suppresses everything **including the detached flush**.
4. carbon side: `HarnessRun` in `schema.prisma` + routes under `apps/api/src/harness/`,
   following the mesh module. Two documented hazards there: Prisma 7 needs a driver
   adapter, and `import type` on a constructor parameter erases the DI token.

Also outstanding: `docs/telemetry.md` claims `telemetry.otlp.enabled` stays false and
`doctor` says why — **neither the config key nor the doctor check exists**. Natural home is
beside DK027.

## 5. Two doctor findings from a real project

Running `dkify migrate --from dk-cli --check` against carbon (a genuine 0.5.0 project)
surfaced two codes the expectations did not predict. Both are dkify-side signals worth
keeping honest:

- **DK018** — pack `kw`'s manifest malformed, declared requirements ignored. Now that
  `dk.pack.v1.json` exists, that manifest can be checked against it directly.
- **DK040** — mesh `on-gh-*` unreachable because `~/.dk-mesh` was never cloned: *"every
  mesh read returns nothing… reads as nothing is happening."* Exactly the `[LOUD]` class
  this stack has been removing elsewhere. Worth asking whether DK040 should be an **error**
  rather than a warning: a mesh that silently returns nothing is indistinguishable from a
  quiet one.

## 6. Verification checklist

- [ ] a consumer validates against `schemas/*.json` — carbon's mesh routes, the canary, or both
- [ ] carbon's reference to `docs/telemetry.md` repointed or the content moved
- [ ] span mapping corrected in the same change as the projection, `dk.gate` from `Run.gates`
- [ ] whitelist test built from a **real** run record, not a synthetic one
- [ ] `DK_TELEMETRY=0` proven to suppress the detached flush
- [ ] DK018 reproduced against `dk.pack.v1.json`
- [ ] decision recorded on DK040 severity
