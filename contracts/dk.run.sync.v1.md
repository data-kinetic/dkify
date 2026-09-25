# Durable run synchronization

The canonical wire schema is generated from `dkify.run_sync.sync_schema()` into
`schemas/dk.run.sync.v1.json`. `fixtures/contracts/run-sync-v1.json` is consumed by
both the Python and Carbon boundary tests. Local `dk.run.v1` remains the ledger
record; the sync envelope contains its explicit, narrower projection.

The client posts to `{api_base}/orgs/{org_id}/runs/sync` after an authenticated,
org-scoped capabilities response advertises `dk.run.sync.v1` and `runSync: true`.
The selected credential profile must match the captured org and API base exactly.
Requests carry `User-Agent: dkify/<version>` and `Idempotency-Key: <mutation_id>`.
The hash is `sha256:` plus the SHA-256 of RFC 8785 canonical JSON for `run` (not the
envelope). Python and JavaScript numeric/Unicode fixtures pin that encoding.

A `200` or `201` is delivered only with a matching `dk.run.receipt.v1` body:
`mutation_id`, `run_id`, `content_hash`, UUID `id`, literal `stored: true` and boolean
`replayed`. Empty/ambiguous success and `409` retain the mutation. Validation
rejections become explicit dead-letter records. Terminal evidence is immutable;
new attempts use new run IDs. `dry_run`, all outcomes and null metrics survive.

Pending deliveries are independent by org, credential profile, destination, sink,
run and mutation. Profile/org/endpoint changes never redirect existing deliveries.
Disabled sinks retain pending evidence and do not probe or send. Legacy unbound
entries stay on disk and require re-export from their original destination context.
One flush lock serializes replay; a fsynced receipt journal precedes deletion.

OTLP posts a standard JSON `ExportTraceServiceRequest` to `/v1/traces`, with typed
`AnyValue` attributes, hexadecimal span IDs and decimal nanosecond timestamps.
Only a valid success response with zero rejected spans clears its independent
queue item. The journal hashes the actual encoded wire bytes for each sink.

`dkify telemetry verify-live` performs a fresh local SQLite integrity check, saves
it as a correlated dry-run record, flushes it, and authenticates a GET of the
receipt's Run ID. It compares the stored run ID, full sync payload and content hash.
Historical journal entries cannot satisfy a new invocation. Verification never
changes consent or deployment gates. `telemetry disable [--sink events|otlp]`
withdraws consent without removing pending evidence.

## v2 and the Feature section

`schemas/dk.run.sync.v2.json` (built by `sync_schema(2)`) differs from v1 in the dashed
`command` spelling and one additive, optional property: `feature` (#400), carrying the
feature's `dk.graph.v1` graph and `dk.stage-status.v1` status beside `run`. The content
hash above still covers `run` only. A destination opts in through `dk.capabilities.v1`
(`runSyncFeature: true`); `schemas/README.md` documents the section for receivers.
