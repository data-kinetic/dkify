# The run ledger

Every invocation dkify makes — a phase of `auto`, a task in `implement`, a wave or worker
in `swarm`, a bare command run — lands as a typed record in `.dk/runs/<run_id>/run.json`.
The ledger is what makes `auto resume`, `implement status`, `swarm` and the cost/leaderboard
reports possible: it is the durable answer to "what actually happened".

```bash
dkify auto status <run_id>        # what a pipeline run did, phase by phase
dkify implement status            # pending tasks + what the ledger says about attempts
```

## The record

Every record conforms to [`dk.run.v1`](../../schemas/dk.run.v1.json) — the exported JSON
Schema that ships inside the package. The three required fields are `run_id`, `command`
and `schema`; everything else is nullable or optional and filled in as the run proceeds.

Kinds — what sort of thing the record describes:

| kind | written by | parent |
|---|---|---|
| `command` | any headless agent invocation | — |
| `phase` | `dkify auto`, one per pipeline phase | the pipeline run |
| `task` | `dkify implement`, one per task | the run that dispatched it |
| `wave` | `dkify swarm` | — |
| `worker` | `dkify swarm`, one per task in a wave | the wave |

`parent_run_id` is the field that makes the tree queryable: a `resume` walks the run's
children to find the first phase without a successful record.

## Outcome — a real vocabulary, not a boolean

`outcome` is one of thirteen values. Several are worth naming because they have no
"failed" shorthand:

| outcome | meaning |
|---|---|
| `done` | the run finished and passed its gates |
| `gate_failed` | work was produced but verification rejected it |
| `reviewer_rejected` | the reviewer pass (distributor) refused the diff |
| `no_result` | no result came back through any channel (missing all four result channels — a real outcome, not an exception) |
| `blocked` | the command stopped and said why |
| `budget_halt` / `turn_halt` | the USD ceiling or the turn cap stopped the run |
| `timeout` / `stuck_loop` | the per-task timeout, or the stuck-loop streak threshold |
| `conflict` | a merge conflict the task could not be reconciled past |
| `sandbox_violation` | a command matched the sandbox denylist |
| `model_error` / `cancelled` | provider error, or the run was cancelled |

## What a record carries

Beyond `outcome` and timestamps:

- **agent / model_alias / model_id** — *what* ran. `model_alias` is the `.dk/models.yaml`
  alias the run was dispatched under; `model_id` is the concrete provider id it resolved
  to. A run that silently used a different model would produce a leaderboard row, a cost
  figure, and a review verdict all attributed to the wrong thing — which is why an unknown
  alias **raises** instead of falling back to the agent's default.
- **tokens / turns / cost_estimate_usd / cost_actual_usd / cost_is_stale** — the spend,
  estimate vs actual, and an explicit staleness flag.
- **files_touched** — what the run wrote.
- **gates** — one `GateResult` per gate run: name, command, exit code, elapsed ms, and
  **tails** of stdout/stderr (bounded).
- **commit_sha / worktree** — what got committed, and where.
- **result_channel** — *how* the result came back (result file / native envelope /
  sentinel line / artifact inspection). See [agents.md](agents.md), "How a result comes
  back".
- **budget_usd / escalation_attempt / superseded_by** — the budget the run was under, how
  many escalation retries it took, and which later run replaced it.

The shape is closed: `additionalProperties: false`, so a field that drifts out of the
schema fails validation instead of quietly widening.

## Redaction

Records are **redacted on write** (see `dkify.ledger.store.redact`): known secret patterns
— API keys, tokens, `Authorization:` lines — are replaced with `REDACTED` before the JSON
hits disk or the append-only audit line. The ledger is designed to be committed; it must
never carry a credential into `git log`.

## Cost capture

`cost_actual_usd` comes from the provider's reported usage when the agent exposes it;
`cost_estimate_usd` is dkify's own estimate from token counts and the alias's price tier.
`cost_is_stale` is set when the actual figure came from a different source than the
estimate — so a report can say "this number is a guess" instead of pretending.

## Ledger files

```
.dk/runs/<run_id>/
  run.json     the record, redacted, per dk.run.v1
```

`dkify auto status` reads these to reconstruct a pipeline run; `dkify implement status`
reads them for recent task attempts, and it decides what is pending with the same
latest-record rule `dkify implement run` uses (a task's latest record is `done`,
`deferred` or `blocked` → landed; anything else, including `discarded` and
`dependency_unmet` → pending); `dkify distributor report` aggregates them into the
telemetry leaderboard and cost summary.