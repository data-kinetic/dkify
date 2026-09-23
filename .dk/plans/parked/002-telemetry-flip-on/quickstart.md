# Quickstart — telemetry-flip-on (dkify#42)

> What a developer new to this feature needs to understand, run, and verify.
> This feature **flips switches, it does not build exporters** — phase 7 shipped
> the whole delivery path. Every flip sits on an external deliverable owned by
> another repo, so the day-to-day work is: verify gates, observe deferral, prep
> the flip, and close out.

## 1. Prerequisites

- Python ≥ 3.11; this repo's interpreter is `.dk/.venv` (Python 3.12.14)
- Read `docs/telemetry-rollout-coordination.md` first — it is the single source
  of truth for gate state (spec FR-011).
- The three external gates (from `contracts/flip-gates.md`):
  - G1 `monorepo#69` — harness route must answer 401 (`data-kinetic-carbon-monorepo`)
  - G2 `dk-alchemy#1705` — per-org ingest tenancy (`dk-alchemy`)
  - G3 `monorepo#65` — real credentials obtainable (no M2M auth yet)

## 2. Run the baseline

```bash
.dk/.venv/bin/python -m pytest tests/test_telemetry_*.py -q
# expect: 153 passed (2026-09-07 baseline)
```

## 3. See the current (inert) state

```bash
.dk/.venv/bin/python -m dkify.cli telemetry status   # consent keys, sinks, outbox, journal
.dk/.venv/bin/python -m dkify.cli doctor            # DK045 explains the OTLP gate
```

Pre-flight facts (2026-09-07, re-probe any time):

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://api.datakinetic.com/health              # 200
curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  https://api.datakinetic.com/orgs/acme/harness/runs \
  -H 'Authorization: Bearer dkify-probe' -H 'Content-Type: application/json' -d '{}'     # 404 → G1 closed
```

A `404` means G1 is closed: harness events are deferred (observable in
`probes.jsonl` once M0 lands), never emitted. `401` means the route is live and
`events.py`'s gate will let harness items flow.

## 4. What ships with this feature

| Milestone | Artifact | When it lands |
|-----------|----------|---------------|
| M0 | `.dk/telemetry/probes.jsonl` probe journal + `status` readout | now (no gate) |
| M1 | flip-wiring tests: 401→journal, 409 no-duplicate, 404-regression, no-egress triple | now (no gate) |
| M2 | `dkify telemetry verify-live` — blocked-reporting path runs today; real path once G3 | now for blocked path |
| M3 | OTLP default flip: `otlp.enabled: true` default, `enable` consents otlp, doctor live text | **gated on G2** (dk-alchemy#1705 acceptance → decision D013) |
| M4 | Close-out: docs/contract caveats removed, coordination map refreshed, issues closed | **gated on M3 + SC-001/SC-003 evidence** |

## 5. Simulate the gates locally (no network)

The probe seam is `transport`; the flush seam is `harness_probe`. Tests stub both:

```bash
# A stubbed 401 probe → harness_ready() True → harness items deliver + journal
# A stubbed 404    → harness_ready() False → items deferred, probes.jsonl records it
# Run them:  tests/test_telemetry_events.py, tests/test_telemetry_probes.py
```

## 6. Run the live-acceptance harness (M2)

```bash
.dk/.venv/bin/python -m dkify.cli telemetry verify-live
```

- No credentials → `BLOCKED: monorepo#65` (exit ≠ 0, never a silent skip — FR-008).
- With real credentials (Clerk + `otlp` namespace in `~/.dk/credentials.json`,
  or `DK_API_TOKEN`): runs one real local run, flushes, then verifies the trace
  is visible in the observability stack under the target tenant and **no other**
  (SC-003). Evidence: trace id, tenant, timestamps.
- CI: the `live`-marked pytest suite drives the same steps.

## 7. When the gates open — flipping

1. G1 opens → no code change needed: `events.py` already probes; re-probe 3×
   (SC-001), confirm a real run's harness events appear in `sent.jsonl`.
2. G2 opens → the **M3 flip commit** lands (default block, `enable`, doctor,
   docs) after decision D013 records the acceptance; existing projects keep
   their choices (merge-not-clobber, FR-006) — nothing re-sends.
3. G3 opens → run `verify-live` to green (SC-003).
4. Close-out (M4): grep the docs and doctor output for "gated on" — must be
   empty; coordination map refreshed within 7 days (SC-006); dkify#42 closed.

## 8. Rules to hold

- **Nothing egresses while any gate is unproven** (US-5 / SC-004) — verify,
  then flip; a blocker is reported, never skipped.
- `DK_TELEMETRY=0` still suppresses everything, including detached flush.
- The three-key consent (enabled + org_id + sink key) is preserved — flipping a
  default never starts exports by itself.