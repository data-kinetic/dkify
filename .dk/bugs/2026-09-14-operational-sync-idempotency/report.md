# Operational synchronization rejects restored-network retries

Exact published 2.2.0rc2 (840ecbc) successfully enrolled two staging checkouts and
reported a process running through completion. During a controlled API outage,
local work completed and its finalized ledger entered the durable pending queue.
After restoring network access, `dkify runs sync` returned accepted=0, pending=1;
the real staging API returned HTTP 400.

`operational_sync.sync` reused `task_sync._request`, whose Idempotency-Key default
is a hash of the full body. Carbon's RunSyncService requires the header to equal
the envelope's mutation_id. The valid payload never reaches persistence.

Published rc2 artifacts remain immutable and this acceptance remains failed.
