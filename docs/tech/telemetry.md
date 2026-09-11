# Telemetry and durable run synchronization

Telemetry is off by default. Carbon run synchronization and OTLP traces are
independent sinks with explicit consent and separate credentials. Source-level
contract tests do not certify production deployment or collector tenancy.

The authoritative local run store is SQLite at `.dk/dkify.sqlite`; `.dk/runs/`
is a compatibility archive. Export derives a whitelist from the existing record.
It preserves lineage, revision/attempt, dry-run state, every outcome and unknown
metrics, while excluding prompts, transcripts, reviewer text, file paths and
stdout/stderr. The repository remote is hashed; touched files become a count.

## Commands

```sh
dkify telemetry status
dkify telemetry preview RUN_ID
dkify telemetry enable RUN_ID --profile default
dkify telemetry disable --sink events
dkify telemetry flush --quiet
dkify telemetry audit RUN_ID
dkify telemetry verify-live
```

Preview and status are local. Enable displays the exact Carbon envelope and
requires the organization ID typed back. It enables the Carbon events sink;
OTLP retains its separate opt-in. Disable preserves queued evidence. The
`DK_TELEMETRY=0` kill switch wins before filesystem or network work.

`verify-live` creates a fresh local integrity-check run marked `dry_run`, sends
it only with existing consent, validates its durable receipt, then authenticates
an exact Carbon readback. It never accepts an old journal entry as fresh proof.

## Delivery contracts

Carbon receives `dk.run.sync.v1` at `POST /orgs/:orgId/runs/sync`. The envelope
contains an immutable mutation ID, a JCS content hash and the whitelisted run.
An authenticated `dk.capabilities.v1` response must advertise compatible run sync.
Only a matching `dk.run.receipt.v1` with `stored:true` confirms delivery. Empty
success, a conflicting receipt and HTTP409 do not delete pending data. These
synchronized observations never dispatch another execution.

OTLP sends standard OTLP/HTTP JSON `ExportTraceServiceRequest` to `/v1/traces`
with typed attributes and hexadecimal trace/span IDs. A successful receiver response
must acknowledge zero rejected spans. Production receivers must support that
encoding and the intended tenancy before promotion. Basic-auth material remains
separate from the Carbon bearer; no platform key is sent to the other sink.

Each queue identity captures organization, profile, exact destination, sink,
run and mutation. Credentials must match that binding, and endpoint construction
is checked before authorization. Enabling both sinks queues both. Changing a
profile, organization, destination or consent leaves the old queue pending.
Retries retain the body, mutation and backoff; HTTP400/422 moves invalid data to
the retained dead-letter area. Legacy unbound entries require explicit recovery.

## Local durability and auditing

The command-end exporter writes the queue and starts a detached flush. Network
latency is outside command execution. Queue writes and sent acknowledgements
flush to disk; the sent journal is appended before queue deletion. A crash or
lost reply can replay a mutation without losing its identity.

`.dk/telemetry/sent.jsonl` records sink, run, organization/profile, endpoint,
mutation/content hash, actual wire byte hash/length and durable receipt. Audit
reconstructs the actual run-sync or OTLP body from the authoritative record and
compares it with those byte hashes. Separate wire bodies appear as separate
renderings; a changed record produces a mismatch instead of a false assertion.

Capability observations persist in SQLite scoped to organization and endpoint.
The shared schemas and Python golden fixture are described in
[the run-sync contract](../../contracts/dk.run.sync.v1.md). Live release evidence
belongs to the accepted shared release manifest, separately from source progress.

## Event and span vocabulary

The durable runtime journal records `run_start`, `run_end`, `exception` and
`timeout`. The exporter creates a `dk.run` root span from the completed run and
one `dk.gate` span for each persisted gate measurement. Gate spans come from the
run's structured `gates` collection, so they remain available when the journal
contains only start and end events. Missing usage and timing remain unavailable;
they are not measured zeros.
