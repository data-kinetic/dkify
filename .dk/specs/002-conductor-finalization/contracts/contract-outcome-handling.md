# Schema Contract: Task Execution Outcome Handling

> The per-task decision matrix `implement_task` enforces — the contract for
> G1/G2/G3 outcome handling in `src/dkify/pipeline/implement.py`.

## Purpose

Defines, for each way a task run can end, exactly what the harness commits, ticks,
rolls back, records, and preserves. This is the contract the 009 delivery violated in
five distinct ways (G1–G5) — it exists so the violations are unit-tested (FR-015).

## Storage

- **Backend**: in-memory decision table (`implement_task`), persisted through the ledger
  and git
- **Location**: `src/dkify/pipeline/implement.py`
- **Lifecycle**: per task execution

## Decision matrix

| Agent result | Real diff? | Gates | Tick | Commit | Ledger outcome | Blocker notes |
|--------------|-----------|-------|------|--------|----------------|---------------|
| `done`, touched ⊆ pipeline, no `[docs]` | — | — | **no** | **no** | `rejected` | kept (`rollback_scoped` with `PIPELINE_PATHS` keep) |
| `done`, declared output path absent from touched | — | — | **no** | **no** | `rejected` (detail names the file) | kept |
| `done`, `[docs]` row | — | run | **yes** | **yes** (all touched incl. pipeline — docs task) | `done` | n/a |
| `done`, real diff | yes | run | **yes** | **yes** (all touched) | `done` | n/a |
| `blocked` / `deferred`, real diff | yes | **not run** (Q2) | **no** | **yes** — *only non-pipeline files* (FR-001) | `deferred` + `commit_sha` | written to `memory/blockers.md` by id (FR-004) |
| `blocked` / `deferred`, no real diff | no | not run | no | **no** (FR-002) | `deferred`, `commit_sha=None` | written to `memory/blockers.md` by id |
| `gate_failed` (red gates) | — | red | no | no — rollback | `gate_failed` | n/a |
| any other result (`model_error`, `timeout`, `no_result`, …) | — | — | no | no — rollback | as today (`failed` status) | n/a |

## Invariants

1. **Diff is defined by the shared predicate** (Q1): a file is *pipeline* iff it is
   under a `PIPELINE_PATHS` prefix; a *real diff* touches at least one non-pipeline
   file. The same predicate decides FR-001 (commit it) and FR-005 (reject without it).
2. **Gates never run on the defer path** (Q2): the external blocker is the reason the
   task did not finish; a green-gate requirement is meaningless until it closes.
3. **The defer commit carries attribution and the trailer**: author
   `Dkify by Data Kinetic <dkify@datakinetic.com>`, subject `T0XX: <desc> (deferred)`,
   body `Run-Id: <run_id>` + blocker refs. No third-party tool trailers (principles
   rule 6).
4. **No empty commit** (FR-002): `commit` returns `None` when nothing is staged; a
   deferred task with no real diff never creates one.
5. **Rejection happens before the ledger/tree is polluted** (Q5): `rejected` records no
   `commit_sha` and ticks nothing.
6. **Blockers outlive rollback** (FR-004): the canonical file
   `.dk/specs/<feature>/memory/blockers.md` is under a `PIPELINE_PATHS` prefix, so the
   keep-set protects it; `record_blockers` is idempotent by identifier.
7. **Resume never double-executes** (FR-010): a task is *landed* iff the ledger has a
   `kind == "task"` record with this feature and outcome ∈ {`done`, `deferred`,
   `blocked`}; `implement_feature` filters those out regardless of the `[x]` tick.

## Batch parent outcome rules (`implement_feature`)

| Task statuses seen | Parent outcome |
|--------------------|----------------|
| all `done` | `done` |
| all ∈ {`done`, `deferred`}, at least one `deferred` | `deferred` |
| any `rejected` / `gate_failed` / `failed` / `blocked` | `blocked` |
| batch interrupted (KeyboardInterrupt) | `interrupted` + resume line (FR-009) |

## Quickstart for a new publisher

1. Read `src/dkify/pipeline/implement.py` and this matrix side by side — the code is
   the contract's single implementation.
2. Change any row here first, then the code, then the FR-015 tests — the three must
   agree; the tests are what make the matrix load-bearing.

## Tags

`[IDMPT]`, `[TESTE]`