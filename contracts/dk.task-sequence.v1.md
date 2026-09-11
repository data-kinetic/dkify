# Certified feature task publication

[NOLOG] `dkify feature publish FEATURE --repository UUID --project UUID --org ORG`
requires a current authoritative `dk.refinement.v1` certificate. The command
checks committed `spec.md`, clarification evidence, `plan.md`, and `tasks.md`
against that certificate, publishes their exact committed byte hashes, and names
the full Git source revision. A checkbox change does not invalidate refinement,
but the artifact hash always describes the committed bytes. Invalid tasks,
unknown dependencies and dependency cycles fail before any request.

`--dry-run` renders the exact request offline. `--profile` and `--api-base`
explicitly bind delivery; credentials must match both organization and endpoint.
The machine-readable contract ships as `schemas/dk.task-sequence.v1.json`.

Preparing a publication reads the current matching repository/feature and saves
its content hash as the `If-Match` base with the immutable payload in SQLite.
`dkify feature sync --org ORG` retries only that binding. A lost reply reuses the
same body, idempotency key and comparison base. An unavailable lookup can prepare
an initial publication without a base; the server rejects it if a current
publication already exists. Retry never fetches a newer base to force an update.

Delivery requires the authenticated `dk.capabilities.v1` response to advertise
`dk.task-sequence.v1` and `taskPublication`. A success response must carry the
matching `dk.task-sequence.receipt.v1` schema, content hash, source revision,
complete task-to-work-item UUID mapping, durable storage flag, and active state.
An old source replay can be durably stored with `active:false`; it is recorded as
superseded and cannot roll back the current sequence. Ambiguous success remains
pending. HTTP 409/412/422 retains the immutable record as conflicted; the operator
reviews the remote sequence and creates a new source revision for reconciliation.
