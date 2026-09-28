# Schema Contract: `dk.stage-status.v2` (Stage 2)

## Purpose

This is the machine-readable view of one feature's stages with closure derived from evidence.
It is emitted by `dkify feature verify F --json`, read by the vendored Plane client (Stage 1),
and carried in `dk.run.sync.v3` `feature.stage_status` (Stage 7). `[FROZN]` `[VERSN]`

## Storage

- **Backend**: none. It is computed from `.dk/specs/<F>/stage-status.md` plus the local git
  object store at read time.
- **Location**: `schemas/dk.stage-status.v2.json`, generated from code (`dkify.schemas`
  `EXPORTS["dk.stage-status.v2"]` → `feature_sync.stage_status_schema(2)`).
- **Lifecycle**: a new version file. `schemas/dk.stage-status.v1.json` is never edited.

## Fields

It is a strict superset of `dk.stage-status.v1`. Every v1 field keeps its name, type and
meaning (A3 in the brief).

| Field | Type | Required | Constraints | Description |
|---|---|---|---|---|
| `schema` | string | yes | const `dk.stage-status.v2` | |
| `feature` | string | yes | as v1 | |
| `default_branch` | string \| null | yes | ref name | the branch ancestry was judged against; `null` without git |
| `stages[]` | array | yes | as v1 | every v1 stage field, including `state`, `task_ids`, `deferred_task_ids` and the gates |
| `stages[].closure` | string | yes | `verified\|claimed\|unverifiable\|contradicted\|open` | derived; see data-model.md |
| `stages[].closure_reason` | string \| null | yes | ≤ 200 chars | why it is not `verified`, e.g. `sha 1a2b… not on origin/HEAD`; `null` when verified or open without evidence |
| `stages[].evidence` | object \| null | yes | | `null` when there is no `**Closed by**:` line |
| `stages[].evidence.sha` | string | yes | `^[0-9a-f]{40}$` | |
| `stages[].evidence.ci_url` | string | yes | `^https://` | |
| `stages[].evidence.ci_conclusion` | string | yes | GitHub vocabulary | passed through unchanged |
| `stages[].evidence.recorded_at` | string | yes | RFC 3339 | |
| `stages[].evidence.source` | string | yes | `gh\|actions\|manual` | |

`additionalProperties: false` at every level, as in v1.

## Invariants

1. `state` (v1) comes from the mark alone. `state == "closed"` if and only if the mark is ✅,
   whatever `closure` says (FR-024).
2. `closure == "open"` if and only if the mark is not ✅.
3. `to_dict(feature)` (v1) output is byte-for-byte unchanged for every existing fixture. The
   test runs every `stage-status.md` fixture in `tests/` and `templates/scaffold/` through v1
   before and after.
4. Evidence is never synthesized. `evidence` is non-null only when a `**Closed by**:` line
   parsed.

## Validation

`tests/test_schemas.py` validates real `to_dict_v2()` output, never a hand-written example.
The drift gate compares the generated file with the committed one.

## Consumers

| Consumer | Reads | Since |
|---|---|---|
| `dkify feature verify --json` | the whole document | Stage 2 |
| vendored Plane client `artifacts.load_stage_view` | `stages[].{id,title,task_ids,closure}` | Stage 1 (falls back to headings when this is unavailable) |
| `dk.run.sync.v3` `feature.stage_status` | the whole document | Stage 7, only for bindings that recorded v3 |
| DK-OS | via v3 | after DK-OS vendors and pins it (out of scope here) |
