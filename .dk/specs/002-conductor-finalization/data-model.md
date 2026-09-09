# Data Model — conductor finalization

> Entities introduced or changed by this feature, their fields, relationships,
> validation rules, and state transitions. Based on
> `.dk/templates/contract-schema-template.md` and grounded in the live code
> (`.dk/specs/002-conductor-finalization/research.md`).

## Entities

### 1. Task outcome

A recorded result for one task execution — the decision record `implement_task`
returns and the ledger stores.

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `task_id` | str | yes | `T\d+`, matches the tasks.md row | The task this outcome is about |
| `run_id` | str | yes | unique, ledger-keyed | The ledger run that produced it |
| `status` | enum | yes | one of: `done` / `deferred` / `blocked` / `rejected` / `gate_failed` / `failed` / `skipped` | **Added**: `rejected` (empty-done, FR-005) |
| `commit_sha` | str? | no | git sha of HEAD after the run | **Changed**: now set for deferred/blocked with a real diff (FR-001) |
| `gates` | GateResult[] | no | from `run_all` | Gate results; *never* present on the defer path (Q2) |
| `detail` | str | no | human-readable | Reason / blocker refs / failing gate |

**Transitions** (per `implement_task`):

```
done ───────────────────────► review gates ──► green ──► (tick, commit) ──► done
                                                └─► red  ──► rollback ──► gate_failed
done ──► touched ⊆ pipeline && !docs ──► rollback, no tick ──► rejected   (FR-005)
done ──► declared path absent from touched ──► rollback, no tick ──► rejected   (FR-006)
blocked|deferred ──► real diff? ──► yes ──► commit(non-pipeline, no tick, no gates) ──► deferred + commit_sha
                                    └─► no  ──► deferred, no commit                    (FR-002)
blocked|deferred ──► blockers non-empty ──► record_blockers(blockers.md)                (FR-004)
other outcomes (failed/gate_failed/…) ──► rollback_scoped(keep=PIPELINE_PATHS) ──► as today
```

Invariants:

- `done` requires a real diff (FR-005), or an explicit `[docs]` row (FR-007).
- `deferred` with a real diff always carries `commit_sha`; without one, `commit_sha` is
  `None` and no commit exists (FR-002).
- No outcome ticks `tasks.md` except `done` (and swarm's `merged`).
- Gates never run on the defer/block path (Q2).

### 2. Ledger run record (`dk.run.v1`)

`Run` in `src/dkify/ledger/schema.py`, stored at `.dk/runs/<run_id>/run.json`.

| Field | Change | Description |
|-------|--------|-------------|
| `outcome` | **union widened** | adds `deferred`, `interrupted`, `rejected` to the `Outcome` Literal |
| `blockers` | **added** | `list[str]`, default `[]` — copied from `Result.blockers` in `run_headless` (today the agent's blockers never reach the record) |
| `task_id`, `feature` | **added to the index row** | `.dk/runs/index.jsonl` gains `task_id` and `feature` so "which tasks are landed in this feature" is a line-scan (R3) |

Validation rules:

- `interrupted` appears only on `kind == "command"` parents (FR-009); a task record is
  never `interrupted` — the in-flight task either recorded its own outcome or was
  killed with no record (today's semantics, unchanged).
- `rejected` appears only on `kind == "task"` records and never carries `commit_sha`
  (rejection is before tick/commit, Q5).
- Append-only: `run.json` is rewritten in place only for the open run; the index is
  append-only per run_id (existing `[IMMUT]` guarantees unchanged).

### 3. Blocker

A recorded obstacle, persisted at `.dk/specs/<feature>/memory/blockers.md` — a
`PIPELINE_PATHS` prefix, so it survives every scoped rollback (G2).

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `identifier` | str | yes | `B\d+`, unique within the file | Referenced by the run's `blockers` list and `error` message |
| `title` | str | yes | from the agent's blocker string | First line of the entry |
| `notes` | str | yes | markdown body | What was tried, workaround, status |
| `status` | str | yes | `Active` by default | Lifecycle marker |

Validation / invariants:

- **Idempotent append**: `record_blockers` skips an identifier already present, so a
  resume can never duplicate a blocker (R5).
- Canonical location only: the file under `FEATURE_DIR/memory/` — the conductor and
  `dk.implement` command bodies already name it.
- The ledger's `Run.blockers` list and the file agree after a deferred/blocked run: the
  run references blockers *by identifier*, and the file holds the detail (FR-004's
  "referenced by its identifier").

### 4. Task dependency edge

A declared ordering between tasks, parsed from the `[needs:…]` marker in tasks.md rows
by `graph/build.py` and stored in `.dk/graph/graph.json` (existing model).

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `frm` | node id | yes | `task:<feature>/T\d+` | The task that waits |
| `to` | node id | yes | `task:<feature>/T\d+` | The task that must land first |
| `type` | `"depends-on"` | yes | fixed | Only declared edges are created by `[needs:]` |
| `source` | `"declared"` | yes | fixed | Distinguishes from inferred `conflicts-with` |

Validation rules:

- `to` must exist in the feature → else `GRAPH-MISSING-DEP` (error diagnostic).
- No cycles → else `GRAPH-CYCLE` (error diagnostic) and `waves()` returns `[]`
  (callers refuse to plan).
- Waves: `A` is scheduled in an earlier wave than `B` whenever `B [needs:A]`
  (topological order; already implemented, pinned by tests this feature adds).

No schema change: R8 confirms the graph already parses, orders, and diagnoses.

### 5. Task-state summary

A derived projection — no storage of its own. Built by
`task_state_summary(root, feature, exclude)` from the ledger
(`kind == "task"`, `feature == <feature>`, latest record per task), one line per
sibling: `T001 done (abc1234)`, `T003 deferred`. Injected into the agent's
`arguments` before each task (G4, FR-008).

Validation rules:

- Sourced from the ledger only — never from the tasks.md tick (a sibling blocked in a
  prior session reads as `deferred`, not pending).
- Excludes the running task itself, so the agent cannot cite its own row as ground
  truth.

## Relationship map

```
tasks.md row ──[needs:]──► Task dependency edge ──► graph.json ──► waves ──► [G6]
tasks.md row ──[docs]──► (whitelist for FR-005)
task execution ──► Run (dk.run.v1) ──► Task outcome ──► ledger (.dk/runs/)
Run.blockers ──► Blocker entries ──► memory/blockers.md   [G2]
ledger (kind=task, feature) ──► Task-state summary ──► agent arguments   [G4]
ledger (done/deferred/blocked) ──► landed set ──► resume filter   [G5]
```

## Migration notes

- `Outcome` widening is additive (`Literal` members) — existing records on disk are
  unchanged and re-load with the same values.
- `Run.blockers` is a new dataclass default — `to_dict()` omits nothing, old JSON
  without the key loads fine (`load` returns raw dicts, not dataclasses).
- Index rows gain two keys — old index lines simply lack them; the landed-query treats
  a missing `task_id`/`feature` as a non-match rather than an error.
- No backward-compatibility risk to the `dk.run.v1` JSON Schema in `schemas/` until a
  regeneration is run; the drift gate in `tests/test_schemas.py` will flag it and the
  schema file must be regenerated in the same change.

## Tags

`[IMMUT]` (ledger append-only), `[IDMPT]` (no task executed twice; blockers idempotent),
`[TESTE]` (FR-015 suite), `[VERSN]` (dk.run.v1 schema regeneration).