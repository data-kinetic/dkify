# Mesh migration and delivery

`POST /orgs/:orgId/mesh/import` accepts `schema: dk.mesh.import.v1`, `kind`, `record`
and `contentHash` (SHA-256 of RFC 8785 JSON for the exact record). Supported kinds
are project, status, handoff and decision. Project and status source IDs are the
project name; handoffs retain their filesystem ID; decisions retain their slug.

The mapper in `dkify.mesh.migration.import_record` preserves original timestamps,
attribution, lifecycle, responses, revisions and decision supersession links.
Responses without stored IDs receive deterministic `<handoff>:response:<index>`
source IDs. Expiry is derived from timestamps and is never imported as a state.

Each first attempt is queued with its original UUID idempotency key before it is
sent. The key derives from origin/org/profile, kind, tag and source identity;
changed content for the same identity conflicts. A matching durable receipt
requires schema `dk.mesh.import.receipt.v1`, kind, sourceId, contentHash, UUID id,
stored true and boolean replayed. Ambiguous replies remain queued.

Migration reports landed, queued, already-present, conflicted and failed counts,
with a fsynced destination-bound checkpoint. It reads each receipt back from the
org-scoped resource and compares the original `importedRecord` hash. Cutover to
HTTP occurs only when every source record passes; the filesystem archive remains.
Reruns reconcile all source records through immutable server receipts.

HTTP cache keys include origin, org, profile, tag and full query. Collection reads
page using limit/offset until complete. Status reads/writes preserve both `activity`
and the `stage` compatibility alias. Unknown legacy queue files and malformed
entries remain visible as pending conflicts; they are never silently deleted or
replayed with another profile.
