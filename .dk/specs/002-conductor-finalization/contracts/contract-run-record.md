# Schema Contract: Ledger Run Record (`dk.run.v1`)

> Formal contract for the persisted run record this feature widens.
> Lives in `src/dkify/ledger/schema.py`, stored as `.dk/runs/<run_id>/run.json`
> with `.dk/runs/index.jsonl` as the scan index.

## Purpose

One durable record per invocation, for every part of the harness. This feature widens
the outcome union (deferred / interrupted / rejected), adds the `blockers` list that
the agent's result carries into the record, and adds `task_id`+`feature` to the index
row so "which tasks are landed in this feature" is a single line-scan.

## Storage

- **Backend**: project-local filesystem (JSON files)
- **Location**: `.dk/runs/<run_id>/run.json` (atomic tmp+`os.replace`); `.dk/runs/index.jsonl` (append-per-run rewrite)
- **Lifecycle**: append-only per run; the open run's `run.json` is rewritten at close

## Fields (delta vs today)

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `outcome` | Literal | yes | union widened: `deferred`, `interrupted`, `rejected` added | See invariant matrix below |
| `blockers` | `list[str]` | no (default `[]`) | copied from `Result.blockers` in `run_headless` | Blocker identifiers/strings from the agent result |
| `task_id` (index row) | str | no | present on `kind == "task"` rows | Enables the landed-query without opening run.json files |
| `feature` (index row) | str | no | same feature dir as the run | Enables the feature-scoped landed-query |

## Invariants: outcome × kind × sha

| outcome | allowed kinds | commit_sha | notes |
|---------|---------------|------------|-------|
| `done` | task, worker, command, phase | may be set (task/worker; never for a parent) | requires a real diff or `[docs]` row (FR-005/FR-007) |
| `deferred` | task | set **iff** a real diff was committed (FR-001/FR-002) | agent-reported `blocked` is mapped to `deferred` (existing pinned behavior) |
| `interrupted` | **command (parent batch) only** | never | FR-009: the parent of a batch killed mid-run |
| `rejected` | task only | never (before tick/commit, Q5) | empty-done rejection, FR-005/FR-006 |
| `blocked` | task/command | n/a | a *task* reporting blocked is re-mapped to `deferred`; the parent of a batch with failed tasks |
| `gate_failed`, `failed`, `timeout`, `no_result`, … | as today | as today | un-changed |

## Indexes

| Index | Keys | Purpose |
|-------|------|---------|
| `index.jsonl` | `run_id`, `parent_run_id`, `kind`, `command`, `agent`, `outcome`, `ts`, **`task_id`**, **`feature`** | one-line scan for "landed tasks in feature F" (R3) and `implement status` |

## Relations

| Relation | Target | Cardinality | Source of truth |
|----------|--------|-------------|-----------------|
| task record → tasks.md row | `task_id` matches `T\d+` row id | 1:N attempts per row | ledger (row tick is the human view only) |
| task record → blocker file | `blockers[]` contains `B\d+` identifiers | M:N | `record_blockers` keeps the file in agreement (FR-004) |
| parent → child runs | `parent_run_id` | 1:N | execution tree |

## Migration Notes

- `Outcome` widening is additive; on-disk records re-load unchanged.
- `blockers` defaults to `[]`; JSON written before the field exists simply lacks the key
  and `Ledger.load` returns a raw dict (no deserialization breakage).
- Index rows written before this change lack `task_id`/`feature`; the landed-query
  treats absence as a non-match (never an error).
- **Schema drift gate**: `schemas/dk.run.v1.json` is regenerated from dataclasses via
  `python -m dkify.schemas`; `tests/test_schemas.py` fails until regenerated — ship the
  regeneration in the same change as the union widening.

## Tags

`[IMMUT]`, `[VERSN]`, `[IDMPT]`