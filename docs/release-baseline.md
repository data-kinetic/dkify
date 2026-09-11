# Shared release contract digests

Carbon maintains the canonical release manifest in `release/baseline.candidate.json`.
It pins both repositories' source revisions and independent package versions, both
image digests, and five dkify contracts:

| Manifest key | Exact schema version |
|---|---|
| `run_sync` | `dk.run.sync.v1` |
| `task_sequence` | `dk.task-sequence.v1` |
| `execution_request` | `dk.execution.v1` |
| `execution_event` | `dk.execution.event.v1` |
| `execution_result` | `dk.execution.result.v1` |

Each schema digest is `sha256:` plus the lowercase SHA-256 of its UTF-8 RFC8785/JCS
canonical JSON. Compute it with `dkify.run_sync.content_hash` on the parsed schema
from `schemas/`. Carbon uses the same convention, so formatting and object key
order do not change the shared digest.

`dkify fleet baseline` accepts only a certified manifest with all five exact schema
versions and nonzero digests, compatible contracts, immutable source/image metadata,
and passing evidence for all mandatory acceptance scenarios. Candidate manifests
remain unconfirmed. Manifest validation alone does not establish a deployment or
live provider verification.
