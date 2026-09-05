# API Contract: Carbon `HarnessRun` ingest (`POST /orgs/:orgId/harness/runs`)

> Formal contract for the durable domain-events sink dkify's telemetry writes to.
> **Ship-gate (FR-017 / SC-012): `events.py` merges only after a live probe shows this
> route exists — `401`, never `404`.** Nothing is built against a sink that is not there.
> The route is delivered by the separate carbon monorepo plan
> (`data-kinetic-carbon-monorepo/.dk/plans/2026-09-02-harness-runs-and-phase-7.md`);
> this document is the dkify-side view of the seam.

## Purpose

Deliver one scrubbed, schema-validated run record per dkify invocation to the hosted
Carbon API, where it becomes a `HarnessRun` row (org-scoped via the `:orgId` path
parameter; tenancy enforced by the existing RLS gate — `/health/rls` → `enforced`).

## Authentication & Authorization

- **Auth method**: `Authorization: Bearer <Clerk token>` from the existing
  `~/.dk/credentials.json` profile (`dkify.auth.load()`), or `DK_API_TOKEN` in CI.
- **Who can call**: an authenticated user whose org owns `:orgId` (ClerkGuard; 401
  without a token, 403 for a different org).
- **Rate limits**: none declared for this route (client backoff owns delivery pacing).

## Endpoints

### `POST /orgs/:orgId/harness/runs`

**Purpose**: ingest one telemetry run record (the projected `HarnessRun`).

**Request headers**:

| Header | Required | Description |
|--------|----------|-------------|
| `Authorization` | yes | `Bearer <Clerk token>` |
| `Content-Type` | yes | `application/json` |
| `Idempotency-Key` | yes | `run_id` — the sink MUST de-dupe on it |

**Request body** (the projected record — scrubbed per `dk.run.v1-telemetry.md`):

```json
{
  "run_id": "2026-09-03T14-00-00Z-dk-plan-abc123def456",
  "schema": "dk.run.v1",
  "command": "dk.plan",
  "kind": "command",
  "parent_run_id": null,
  "agent": "goose",
  "model_alias": "impl-mid",
  "model_id": "claude-sonnet-4-5",
  "started_at": "2026-09-03T14:00:00Z",
  "ended_at": "2026-09-03T14:05:12Z",
  "outcome": "done",
  "result_channel": "file",
  "turns": 14,
  "tokens": { "prompt": 120000, "completion": 48000, "thinking": 9000 },
  "cost_estimate_usd": 1.24,
  "cost_actual_usd": 1.19,
  "cost_is_stale": false,
  "files_touched_count": 6,
  "gates": [
    { "name": "tests", "command": "make test", "exit_code": 0, "elapsed_ms": 128000, "passed": true }
  ],
  "remote_hash": "sha256:9b7c…",
  "feature": "001-phase7-telemetry",
  "task_id": null
}
```

**Response — 200/201**:

```json
{ "id": "uuid", "run_id": "<echoed>", "status": "stored" }
```

**Error responses**:

| Status | Condition | Meaning for the outbox |
|--------|-----------|------------------------|
| `400` | invalid body | **dead-letter on sight** — retrying cannot fix it |
| `401` | missing/invalid token | retry — transient credential state |
| `403` | org mismatch / tenancy | retry then dead-letter |
| `404` | route absent | **the probe gate failed — dkify never emits** |
| `409` | duplicate `Idempotency-Key` | treat as delivered (de-dupe) |
| `429` / `5xx` | rate limit / server | retry on the outbox backoff |

## Probe (the merge gate)

Before `events.py` is wired in, a live probe must show the route exists:

```bash
curl -s -o /dev/null -w '%{http_code}' -X POST \
  https://api.datakinetic.com/orgs/X/harness/runs \
  -H 'Authorization: Bearer bogus' -H 'Content-Type: application/json' -d '{}'
# 401 → exists (behind Clerk auth) → events.py may merge
# 404 → does not exist → no harness events are emitted; exporter continues OTLP-only
```

Until the probe returns 401, `events.py` ships but is **unwired** (dead code behind a
`probe_harness_runs()` gate that returns not-ready), and SC-012 holds: no harness events
are emitted against a 404.

## Invariants

- Nothing egresses without `validate_payload` (the body is the payload + derived
  fields — same whitelist).
- `Idempotency-Key: run_id` makes retries safe: a delivered-but-unacknowledged POST
  replays as a 409, which the outbox treats as success.
- A 400 (validation) is never retried — it dead-letters immediately, with one log line.

## Tags

`[PRIVY]`, `[ZVAL]`, `[IDMPT]`, `[BRKR]`, `[DETCH]`