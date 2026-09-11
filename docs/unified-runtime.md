# Refinement and verified task execution

SQLite (`.dk/dkify.sqlite`, or the configured store path) is the local run authority.
A failed database write does not acknowledge completion or export telemetry. JSON run
files are compatible archives, never an automatic fallback. `dkify store recover`
reports missing, conflicting and invalid archive records. `--apply` imports only
missing valid rows; disagreements leave the SQLite record and archive untouched and
return a nonzero status. `--json` emits the full recovery report.

## Entering execution

`dkify implement run` and `dkify swarm run` require a verified task sequence before
spending an agent invocation. The prerequisite includes spec, clarification, plan and
task artifacts. A successful ordered auto pipeline records a refinement certificate in
SQLite. The certificate hashes the artifact contents; changing a checkbox does not
invalidate it, while changing the plan or task description does.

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
