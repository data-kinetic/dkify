# Contract — the runner boundary

**Status: observed, not proposed.** This describes architecture already in
place on dkify `main` @ `697bf60` and Carbon `origin/main`. It is written down
so a future change cannot drift from it without noticing (D201, D202, D205).

## dkify.execution owns

| Concern | Mechanism | Source |
|---|---|---|
| Admission | atomic slot reservation in SQLite before execution | `docs/user-guide/arc-worker.md` |
| Capacity | 429 at capacity, **no job created** | " |
| Storage | 507 on insufficient storage or reserve, no job created | " |
| Identity | identical replay -> 200; conflicting content for an existing identity -> 409 | " |
| Identity tuple | `(internalRunId, runId, orgId, attempt)` | `execution/contract.py:32` |
| Validation | `dk.execution.v1` and `v2` | `execution/contract.py:8-9, 40` |
| Isolation | per-attempt `HOME`, tmp, XDG; no control-token inheritance | `arc-worker.md` |
| Limits | 1 Hz watchdog over job bytes, storage, file count, free space, runtime | " |
| Termination | process-group stop; restart marks attempts interrupted, never auto-restarts | " |
| Result | `dk.execution.result.{v1,v2}` + ledger record | `schemas/` |
| Verbs | `prepare`, `run`, `serve` | `execution/cli.py` |
| Pin | `/opt/dkify/runner-pin` = `git:<40-char sha>` | `execution/worker.py:232` |

## The placement provider owns

| Concern | Implementations on Carbon `main` |
|---|---|
| Where the job runs | `arc-provider.ts`, `e2b-provider.ts`, `local-provider.ts` |
| Getting the pinned runner there | GHCR image by sha; E2B checks `/opt/dkify/runner-pin` |
| Delivering per-request credentials | `execution-credentials.ts`; explicit envelope only |
| Streaming events out | `RunSession.stream`, `log-streamer.ts` |
| Abort plumbing | `RunSession.abort()` -> executor `DELETE` |
| Collecting the result | `RunSession.collect()` -> executor's envelope, unmodified |
| Session bookkeeping | `execution-session.ts`, `execution-validation.ts` |

`e2b-provider.ts` runs, verbatim:

```
python -m dkify.execution prepare --request … --root … &&
python -m dkify.execution run     --request … --root …
```

Its file header states the invariant this contract exists to protect:

> `// [NOLOG] E2B executes the same pinned dkify worker as local and ARC.`

## The placement provider must not

- Define its own admission or capacity semantics.
- Construct or reshape a result envelope.
- Shell out to an agent CLI directly.
- Widen credentials or environment at request time.

## Wire

```
POST   /executions/{internalRunId}/{attempt}    Bearer   -> 201 | 200 | 409 | 429 | 507
GET    /executions/{internalRunId}/{attempt}    Bearer   -> status, events cursor
DELETE /executions/{internalRunId}/{attempt}    Bearer   -> cancel
```

### Command ids on this wire

| Schema | `command` enum | Status |
|---|---|---|
| `dk.execution.v2` | `dk-clarify`, `dk-implement`, `dk-plan`, `dk-specify`, `dk-tasks` | **current** — what Carbon emits |
| `dk.execution.v1` | `dk.clarify`, `dk.implement`, `dk.plan`, `dk.specify`, `dk.tasks` | frozen legacy |

**Dashed is the canonical wire form.** dkify's job is to upgrade a v1 request to
it, not to downgrade a v2 request away from it — see A-INV in
[../memory/decisions.md](../memory/decisions.md). `to_v1_command()` belongs only
where a v1 artefact is emitted, principally the `dk.run.sync.v1` telemetry
projection.

## What this contract deliberately does not add

No `/v1/runs`. Pack verbs execute here (D206). The hydrogen pack-catalog kit's
`/v1/catalog` survives as a **read** projection of `pack.yaml`; its `/v1/runs`
does not — three providers and two schema versions have already converged on
this executor, and a fourth surface would fork that convergence.
