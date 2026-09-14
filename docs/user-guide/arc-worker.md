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
