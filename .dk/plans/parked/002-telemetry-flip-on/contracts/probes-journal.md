# Contract: probe record journal (`dk.probe.v1`)

> The append-only journal of harness-route probe results, and the observable
> record of every deferral decision (FR-001, US-5). **File**:
> `.dk/telemetry/probes.jsonl` (machine-local, gitignored via `/dk/telemetry/`).
> **Writer**: `dkify.telemetry.probes.record()` — called once per flush pass by
> the pass that consumed the probe (`[IMMUT]` append-only, following the
> `sent.jsonl` pattern from `journal.py`). **Readers**: `dkify telemetry status`
> (last probe), doctor DK045 (gate/deferral explanation), tests.

## Record shape

One JSON object per line, append-with-flush, atomic-rename append like the sent
journal. No line is ever rewritten or deleted (`[IMMUT]`).

```json
{
  "schema": "dk.probe.v1",
  "ts": "2026-09-07T06:00:00Z",
  "endpoint": "https://api.datakinetic.com",
  "org_id": "acme-corp",
  "status": 401,
  "ready": true,
  "scope": "flush:2026-09-07T06-00-00Z-pass3",
  "delivered": 1,
  "deferred": 0
}
```

| Field | Type | Required | Contract |
|-------|------|----------|----------|
| `schema` | string | yes | fixed literal `"dk.probe.v1"` — the version marker (`[VERSN]`) |
| `ts` | string | yes | ISO-8601 UTC, parseable, monotonic per writer |
| `endpoint` | string | yes | the configured events API base (a public constant — `auth.DEFAULT_API_BASE` default); never a credential |
| `org_id` | string \| null | yes | the consent-config tenant probed; `null` only when the probe could not run (no consent keys) |
| `status` | int | yes | HTTP status observed, or `0` for `NETWORK_ERROR` (the module's fail-closed sentinel) |
| `ready` | bool | yes | `status not in (404, 0)` — exactly `probe_harness_runs`' answer |
| `scope` | string | yes | the flush pass that consumed the probe (pass id and/or the run ids it decided) |
| `delivered` | int | yes | harness items delivered in that pass (0 pre-flip) |
| `deferred` | int | yes | harness items deferred by that pass — the observable deferral |

**Never present**: `Authorization` headers, tokens, passwords, cookies, spans
or payloads. The probe deliberately uses a fake token and the journal records
only status + counts (`[NOLOG]` — tested with a credential-shaped fixture).

## Validation (hand-rolled, mirrors `validate.py` — no runtime `jsonschema`)

A `validate_record(record) -> list[str]` checker rejects:

- `schema != "dk.probe.v1"`
- non-int `status`, or `status` outside `0..599`
- `ready != (status not in (404, 0))` — the record may never disagree with the gate
- `ts` not ISO-8601 UTC
- any key outside the field set, or any field named `authorization`/`token`/`password`
- `delivered`/`deferred` not non-negative ints

An invalid record refuses to be written (same stance as `validate_payload`
refusing egress: an unreadable journal is reported, never silently written).

## Read APIs

- `recent(project_root, n=1) -> list[dict]` — last n records (status readout).
- `last_status(project_root) -> (status, ready, ts) | None` — the current gate
  observation for doctor/status ("route answered 404 at <ts> — harness events
  deferred", US-5).
- Iteration is append-only; no delete/rewrite API exists (test-asserted).

## Tests

- `[IMMUT]` append-only: attempt to rewrite/delete a line is rejected.
- `[NOLOG]` credential-shaped fixture never appears in any record.
- `[ZVAL]` a mutated record (wrong `ready`, wrong `schema`) fails validation.
- `[IDMPT]` two passes observing the same status write two distinct records —
  the journal is an audit log of observations, not a state cache.
- Determinism: `record()` with a frozen clock + fake scope writes the exact
  expected line.