# Standalone, connected, and delegated execution [NOLOG]

`dkify auto` and `dkify implement` work without a Carbon account. Mesh enrollment is
optional and never starts an execution worker. Provider credentials still belong
to the locally configured agent.

For connected use, sign in with `dkify auth login`, select the HTTP mesh, then run
`dkify mesh enroll --repository <repository-uuid> --project <project-uuid>`.
A unique GitHub remote can resolve the repository automatically; ambiguous projects
need explicit selection. Acknowledged bindings are machine-local and belong to the
checkout, profile, organization and API origin. Repeating enrollment repairs a
partial registration without inventing a running session.

Enrolled harness commands appear under the repository in Fleet. Final operational
run records synchronize independently of optional OTLP telemetry. Offline delivery
remains pending; `dkify runs sync` retries the exact original destination and bytes.
Neither reauthentication nor changing a profile silently redirects pending records.

## Receive work explicitly

Install the pilot wheel or accepted stable release, then run:

```bash
dkify worker start --agent goose
```

Use Goose 1.50.0 or newer. Other installed supported agents can be named with
repeatable `--agent` options. Workers require a clean provenance-identified harness,
run in the foreground, and execute one job at a time. `--once` claims at most one
job. Carbon's dispatch control or `dkify runs submit` selects a local workspace
explicitly; no hosted/local fallback occurs.

Execution uses an isolated checkout at the pinned revision. The enrolled working
tree remains unchanged. Requests, interrupted checkouts and delivery receipts are
retained privately under `${XDG_STATE_HOME:-~/.local/state}/dkify/workers/`.
A durable attempt is never reexecuted on restart: a completed result is replayed,
otherwise the server records interrupted execution before an explicit retry.

A lease renews every 30 seconds and expires after 120 seconds. The supervisor and
child watchdog stop the process group before expiry, including supervisor death.
The server fences late results and records expiry independently of frontend traffic.

`dkify worker disable` (or Fleet's Disable action) stops further work and requests
active cancellation. `dkify worker enable` explicitly reenables registration;
starting the process again is separate. Disabling is never undone by background
registration or a restart.

The pilot does not certify hosted provider parity, live grants, or a stable release.
Those require the shared acceptance evidence described in the release baseline.

### Submit published work and retry explicitly

Use the published feature UUID together with its work item. The CLI forwards both
identities to Carbon; the server validates the published task sequence.

```bash
dkify runs submit dk.implement --feature FEATURE_UUID --work-item WORK_ITEM_UUID --target local --workspace WORKSPACE_UUID --agent codex
```

For hosted execution, use `--target hosted` and omit `--workspace`. Enrolled
repository/project settings are reused; explicit `--repository` and `--project`
remain available. `--source-revision` must match the published source.

Retry a terminal run using `--parent-run RUN_UUID` together with the same feature,
work item and command. The CLI reads Carbon's retry eligibility, preserves the
original source and sends explicit parent lineage. A retry is separate from a new
refinement-stage continuation and may select an eligible hosted or local target.

```bash
dkify runs submit dk.implement --feature FEATURE_UUID --work-item WORK_ITEM_UUID --parent-run TERMINAL_RUN_UUID --target hosted --agent codex
```

The CLI refuses disabled retry actions or changed project/repository/feature/task
identities. Carbon remains the lifecycle and eligibility authority. These options
are a post-rc6 source change; use a subsequently published artifact that contains
them, not the immutable rc6 package.
