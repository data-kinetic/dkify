# ARC execution service

The 2.2.0rc2 pilot serves authenticated internal/system execution requests using
`python -P -m dkify.execution serve`. Run one service process per persistent data
directory, behind the Carbon staging HTTPS proxy. Set `ARC_EXECUTION_TOKEN` to a
random secret of at least 32 characters. The protocol remains POST, GET and DELETE
`/executions/{internalRunId}/{attempt}` with Bearer authentication.

```sh
python -P -m dkify.execution serve --directory /data/executions \
  --host 0.0.0.0 --port 8088 --max-concurrent 1 \
  --max-storage-bytes 8589934592 --min-free-bytes 2147483648 \
  --max-job-bytes 2147483648 --max-file-bytes 268435456 \
  --max-runtime-seconds 3600 --max-files 100000
```

These are the defaults. All values must be positive integers, with file limit no
larger than job limit and job limit no larger than storage limit. A free-inode
reserve of 10,000 is also required where the filesystem reports inode capacity.
Use a dedicated 10 GiB volume for this configuration and container CPU/memory
limits. The PVC capacity alone does not enforce a per-job filesystem quota.

Admission reserves a slot atomically in SQLite before starting execution. At
capacity, HTTP 429 creates no job. Insufficient storage or reserve returns HTTP
507 without creating a job. Identical replay returns HTTP 200 even while full;
conflicting content for an existing identity returns HTTP 409. Events, result
receipts and attempt identity remain durable. Credentials never enter this ledger.

A service restart marks unfinished attempts interrupted and retains their
checkouts; it never silently restarts execution. Submit an explicit new attempt
after reconciliation. Cancellation stops the process group before freeing its
slot. Graceful shutdown also stops children and records interruption before
releasing exclusive ownership of the data directory. Use a singleton deployment
with a Recreate rollout strategy, so a replacement cannot compete for that ledger.
For forced termination, stop the whole container/cgroup: killing only the service
PID with SIGKILL cannot run cleanup or guarantee its descendants have stopped.

Execution receives only approved per-request provider/GitHub credentials and a
small platform environment allowlist. It does not inherit the ARC control token,
Doppler token, database credentials, Carbon credentials, ambient provider secrets
or Git configuration. Each attempt has isolated HOME, temporary and XDG directories;
Python imports resolve from the installed harness. Supply provider credentials
explicitly in the authenticated execution envelope. Install required agents in
the container image rather than relying on a developer's home configuration.

A kernel file-size limit is inherited by execution descendants. A watchdog checks
aggregate job bytes, storage bytes, file count, free space and elapsed runtime
every second; a breach stops the process group and persists a failed result with
limit evidence. Aggregate usage can overshoot between scans: this is monitored
admission and termination, not a hard aggregate quota or a hostile-code sandbox.
Use a dedicated volume and container isolation; keep control-plane secrets outside
job-accessible mounts. Retained evidence consumes the same budget. Archive it
before deleting completed attempts; this service never silently evicts receipts
to accept more work.

Pilot checks cover concurrent admission, duplicate delivery, restart, cancellation,
control-secret isolation in a real subprocess, kernel file limits, aggregate
storage termination, runtime termination and exclusive directory ownership.
Stable promotion still requires the shared Carbon/E2B/ARC acceptance ledger.

Delegated execution requires Linux with subreaper and pidfd syscalls available.
Readiness probes these primitives before accepting work. Each attempt has a
separate ownership guard: nested agent/gate sessions remain owned even after
forking or daemonizing. Controller death, cancellation, lease loss and normal
completion drain owned descendants before releasing the inherited storage lock.
A replacement server cannot reconcile or accept work while that lock remains held.
If the kernel cannot reap an owned process, shutdown remains unconfirmed and
capacity stays occupied; there is no fallback that kills the guard and reports
clean shutdown. Standalone execution does not require this delegated boundary.

## Sandbox runs: posting to DK-OS ingest

`python -m dkify.execution run --request <path|-> --root <dir>` executes one request
and prints `dk.execution.event.v2` rows, then one `dk.execution.result.v2`, to stdout.
Inside a DK-OS sandbox it also posts them to the run's ingest routes, natively, when
DK-OS sets these three variables:

| Variable | Used for |
|----------|----------|
| `DK_EVENTS_URL` | POST `{"events": [...]}` with 1–100 event rows per batch. A batch is sent when it reaches 100, after 2 s, and at exit. |
| `DK_RESULT_URL` | POST the final result document once, after the last event batch. |
| `DK_EVENTS_TOKEN` | Sent as `Authorization: Bearer <token>` on both. It is never logged or printed. |

Either URL may be set alone. With neither set, the worker behaves exactly as before and
contacts nothing. A URL without `DK_EVENTS_TOKEN` (unset, empty or blank) is the same:
nothing is posted, since every request would be refused 401, and the worker prints one
stderr line per process naming `DK_EVENTS_TOKEN` (never a value). That is not a delivery
failure: the result carries no `deliveryError` and the outcome and exit status are those
of a run with no ingest variables. Stdout is the same either way, so a wrapper that reads it keeps
working, and switching from the DK-OS in-template shim is a change of start command only.

Delivery retries 5xx responses and connection errors with exponential backoff (five
attempts), waits for `Retry-After` on a 429, and reports any other 4xx on stderr without
retrying. Each request has a 10 s timeout; draining queued events at exit is bounded to
30 s and the result post to another 30 s, so a hanging endpoint cannot keep the worker
alive. A failed post never changes the run's outcome or exit status. It is reported on
stderr and, on a v2 result, recorded in the optional `deliveryError` field of the copy
printed to stdout. The posted result never carries `deliveryError`: DK-OS pins the schema
without it. It will be posted once a receiver's capabilities advertise support for it. If the worker fails before it produces a
result, it still posts a `failed` result to `DK_RESULT_URL`. The result post has its own
budget and is always attempted, even when event delivery was abandoned. A SIGTERM or
SIGHUP during delivery stops further event batches, still posts the result within about
5 s, and then exits with 128 + the signal number.

## Command body trust

Hosted execution selects the command source before reading project instructions.
Installed wheel commands require `DK_TRUSTED_COMMANDS_DIGEST` to match the digest of
all installed core command bodies. Missing trust metadata or a mismatch refuses
execution before launching an agent. Explicit `.dk/overrides/commands/` bodies and
pre-migration `.dk/commands/` bodies instead must be tracked inside the pinned clean
checkout; symlinks in their paths are refused. Gate definitions retain the same
checkout validation regardless of command source.

The runner Dockerfile hashes the actual built wheel, carries `commands-digest.txt`
in `/dkify/dist`, and seals a copy at `/opt/dkify/commands-digest.txt` beside
`runner-pin`. Its build verification compares that digest with the installed
commands and checks the sanitized worker environment. The server projects the
image value as `DK_TRUSTED_COMMANDS_DIGEST`; request credentials cannot supply or
overwrite this value or the runner pin. The protected file takes precedence over
the operator environment. Outside this image, operators must supply the digest
from the corresponding trusted release artifact in the environment.

`python scripts/build-release.py --output <empty-directory>` emits the same digest
from its built wheel and includes it in both `release.json` and `SHA256SUMS`.
Existing image build commands and source-SHA arguments are unchanged. DK-OS-v3
runner images must adopt this build metadata before using wheel-backed commands;
no request-schema change is required. Rebuild and verify the image before rollout.
