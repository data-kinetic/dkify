# Refinement and verified task execution

SQLite (`.dk/dkify.sqlite`, or the configured store path) is the local run authority.
A failed database write does not acknowledge completion or export telemetry. JSON run
files are compatible archives, never an automatic fallback.

**Authority is split by kind, not by store (D106).** `tasks.md` owns what a task
*is* — its id, description, dependencies, `[model:alias]` marker and stage
membership — and those live in the committed file because they are the project's
to edit. SQLite owns what *happened* to it: the tick, the outcome, the run, and who
decided. The checkbox stays in `tasks.md` because a human reading a diff needs it,
but it is rendered from `work_items`, not read as truth.

A hand tick is therefore an input event rather than a state change. `dkify store
status` reports both sides of any disagreement and exits non-zero; `dkify store
reconcile` records the verdict with an actor and a required reason. Neither side is
silently adopted and neither is silently overwritten, which is the failure this
replaced: `work_items` used to be rebuilt from the markdown on every status call, so
the store always agreed with the file and a disagreement could not be seen.

Which store holds each append-only record is declared per record type (D026), not
globally: runs are SQLite, while `~/.dk/sessions.jsonl` and the telemetry journal are
JSONL because they are appended by a hook that must not block a session start and must
survive a session dying abruptly. `dkify store recover`
reports missing, conflicting and invalid archive records. `--apply` imports only
missing valid rows; disagreements leave the SQLite record and archive untouched and
return a nonzero status. `--json` emits the full recovery report.

## Entering execution

`dkify implement run` and `dkify swarm run` require a verified task sequence before
spending an agent invocation. The prerequisite includes spec, clarification, plan and
task artifacts. A successful ordered auto pipeline records a refinement certificate in
SQLite.

The certificate hashes artifact *content* (`dk.tasks-fingerprint.v1`). Checkboxes,
`/dk-stage` deferrals (`- [ ] ⏸ T043 (deferred — …)`) and routing markers (`[model:]`,
`[model-auto:]`, `[reviewer:]`, `[kind:]`, `[needs:]`) do not invalidate it. Changing the
spec, the plan, or a task's description, paths, `[P]`, `[US…]`, `[intent:]` or `[docs]`
does — including an `analyze --fix` run outside `dkify auto` (inside it, the final phase
re-certifies). Certificates recorded by earlier releases stay valid; if their tasks.md has
since changed only in those ignored fields, dkify proves it from git history. The error
names the file that changed.

For existing artifacts that have been reviewed, explicitly adopt them:

```sh
dkify graph adopt --feature 001-example
# Or when accepted clarification decisions are in another feature-local file:
dkify graph adopt --feature 001-example --clarify-evidence .dk/specs/001-example/decisions.md
```

The default clarification evidence is a `Clarifications` section in `spec.md`.
Missing or stale evidence refuses execution and prints the remedy. Merely importing an
issue or writing `tasks.md` does not create a certificate. A task must be a pending row
in that verified sequence. Swarm validates each checkout against its parent certificate.

## Optional reviewer

Existing `reviewer.enabled: true` settings were inert on implement/swarm. They do not
activate a reviewer after upgrading. Opt in with `--reviewer <configured-agent>`, or
with this block in `.dk/gates.yaml`:

```yaml
reviewer:
  schema: dk.reviewer.v1
  enabled: true
  allow_self_review: false
  timeout_s: 300
  # agent: codex
```

Automatic selection uses an installed, configured agent that supports headless runs
and differs from the implementer. An explicit agent never falls back silently.
`--allow-self-review` permits the implementer to review; `--no-review` disables the
optional pass for one run. The reviewer uses the existing adapter and result envelope,
with `{score, approved, blockers, nits}` in `payload`. Approval requires score at least
three and no blockers. Verdicts remain linked to the implementation run in SQLite.

A rejected review triggers scoped rollback and persists blockers. Missing tools,
unavailable reviewers, malformed verdicts and timeouts preserve work and leave the task
unticked. A reviewer that changes already-verified project files cannot approve that
work. Swarm retains unsuccessful worktrees and merges only committed, verified `done`
results; blocked and deferred work never merges as success.

## Triage and conductor refinement

`dk.triage.v1` is an intent artifact. It is validated by `graph import-triage`, stored
under `.dk/triage/`, and loaded into the dependency graph with source provenance.

```yaml
schema: dk.triage.v1
id: endpoint-review
source_revision: abc123
verified_by: developer
intents:
  - id: api
    kind: issue
    repository: data-kinetic/carbon
    number: 12
    title: Add endpoint
    source: https://github.com/data-kinetic/carbon/issues/12
  - id: client
    kind: issue
    repository: data-kinetic/dkify
    number: 13
    title: Use endpoint
    source: https://github.com/data-kinetic/dkify/issues/13
    needs: [api]
batches:
  - id: api
    intents: [api]
  - id: client
    intents: [client]
```

```sh
dkify graph import-triage review.yaml
dkify graph triage --json
dkify graph refine 'issue:data-kinetic/carbon#12' --agent claude
```

Issue identity is repository plus issue number; non-issue identity is kind plus source.
Repeated imports preserve provenance without duplicating nodes. Conflicting content,
missing references and cycles are explicit errors. Severity metadata, when supplied,
requires a source revision, verifier and evidence.

Triage batches order refinement, never executable task waves. `graph refine` runs the
real specify → clarify → plan → tasks pipeline, preserving the source intent in the
SQLite parent record. It resumes an existing source pipeline instead of creating a
second feature. A blocked phase stops the pipeline and is retried on resume. Conductor's
`triage` and `refine` modes enter this route before requiring tasks.

### Goose recipe compatibility

Generated recipes require Goose **1.50.0 or later**. Earlier versions may lack the
`replace` filter needed to preserve multiline and quoted arguments
through Goose's template-then-YAML rendering. Upgrade Goose before regenerating
recipes with `dkify upgrade`. The release CI verifies the actual 1.50.0 renderer,
including quoted, YAML-like and template-like input, control characters, and trailing
newlines. Run it locally with `DKIFY_GOOSE_RENDER_BINARY=/path/to/goose pytest tests/test_goose.py`.

### Enrolled checkouts and explicit submission

`dkify mesh enroll --repository UUID --project UUID` attaches the current checkout
to an existing Carbon repository and project. Repository selection is optional when
the GitHub origin matches uniquely; project selection is required when more than one
project contains that repository. Enrollment registers Fleet membership without
starting an agent. The acknowledged binding stays in this checkout's local SQLite
store, including the selected credential profile and destination, without credentials.
A failed second registration remains pending; rerun enrollment to reconcile it.

Bound harness commands create process sessions automatically. An unavailable Carbon
API reports synchronization as pending and does not block local execution. An
unenrolled standalone invocation does not contact Carbon. Finalized enrolled runs
enter a durable operational queue independently of optional telemetry (including
when `DK_TELEMETRY=0`). `dkify runs sync` retries the captured destination and exact
mutation at DK-OS `POST /v1/run-sync` (#480), under the enrollment's confirmed org slug;
verified receipts (including `replayed: true`) stop retries. A 409 (`conflicted`), a
400 (`rejected`) or a 200 whose receipt dkify cannot match (`unconfirmed`) is reported
and held, not re-sent on its own: `dkify runs sync --retry rejected|unconfirmed`
re-queues the same bytes and `--discard <state>` drops them. A 401/403 stops that pass
and names the `dkos:runs:write` scope. Runs queued for a different org than the
checkout's completed enrollment are `stranded` until it enrolls there again or
`--discard stranded` drops them; without a completed enrollment they simply wait. Composed runs suppress intermediate exports until verification
completes. Runs go out as `dk.run.sync.v2`; when enrollment finds that the destination
advertises `runSyncFeature`, they carry the optional `feature` section — the run's feature graph (`dk.graph.v1`) and stage
status (`dk.stage-status.v1`), derived from its spec directory; rerun enrollment to pick
up a destination's new capability. See `schemas/README.md`. Feature publication uses
the acknowledged repository and project by default.

A DK-OS sandbox runs the pinned worker (`python -m dkify.execution run`) with the
run's ingest endpoints in `DK_EVENTS_URL` and `DK_RESULT_URL` and its per-attempt credential
in `DK_EVENTS_TOKEN`. The worker posts its events and result there itself, and still
prints them to stdout. With the variables unset, it posts nothing. See
[the worker guide](user-guide/arc-worker.md#sandbox-runs-posting-to-dk-os-ingest).

Use `dkify runs submit dk-specify --work-item UUID` for explicit hosted submission,
then `dkify runs status UUID` or `dkify runs cancel UUID`. Refinement stages consume
Carbon's available actions and verified predecessor revision. `--target local`
selects the enrolled workspace, or use `--workspace UUID`; it requires a separately
started, eligible worker. Mesh handoffs themselves never dispatch execution.
