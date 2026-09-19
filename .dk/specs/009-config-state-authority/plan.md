# Implementation Plan — Config and State Authority

**Date:** 2026-09-19
**Spec:** [spec.md](spec.md)
**Research:** [research.md](research.md)
**Implementation home:** dkify

## Summary

Turn `dkify.config` from a 105-line reader of one file into a small typed
registry over all of them, then move task execution state out of markdown
checkboxes and into `work_items`, leaving the checkbox as a rendered
projection.

**Technical approach:** a declarative schema registry beside `config.py`; one
resolver; a `command-id` type wired to `commands.available()`; a doctor check
generated from the registry; then a write-through path in
`pipeline/implement.py` and `pipeline/swarm.py` that replaces the
`ingest_work()` batch join.

## Technical context

| Dimension | Value |
|---|---|
| Language | Python >= 3.11 |
| New runtime deps | **none** |
| Touches | `config.py`, `doctor.py`, `check.py`, `store/work.py`, `store/db.py`, `pipeline/implement.py`, `pipeline/swarm.py`, `pipeline/auto.py`, `tags/`, `scaffold/` |
| Storage | existing `.dk/*.yaml`, existing `.dk/dkify.sqlite` |
| Tests | pytest; fixture project reproducing the 2026-09-19 `auto.yaml` break |
| Migration | in-place, idempotent, no user action required |

## Constitution

Honour dkify principles: simple, complete, senior. Fail closed on manifests. No
speculative layer — every field type in the registry exists because a real
field needs it. One interpreter. Secrets never under `.dk/`.

## Phases

### Phase 0 — Reproduce and pin the defect (half day)

- Fixture project with `.dk/pipelines/auto.yaml` naming dotted commands.
- Failing test: the brief reaches specify. Today it does not
  (`pipeline/auto.py:358` returns `feature or ""`).
- Failing test: `dkify doctor` reports the finding. Today it says `0 to fix`.

**Gate:** two red tests that describe the observed 2026-09-19 behaviour.

### Phase 1 — Schema registry and resolver (2-3 days)

- `config/registry.py`: one declaration per `.dk` config file — path, owner
  module, schema, field types.
- `config/types.py`: `command-id`, `path`, `agent-id`, `model-alias`,
  `duration`, `bool`, `enum`.
- `config/resolve.py`: the four-layer precedence of D103, and provenance
  capture (layer, file, line) for `explain`.
- `command-id` calls `normalize_command()` and warns on a dotted legacy value.
- Keep `read_config()` as a thin compatibility shim so the 22 existing importers
  keep working unchanged.

**Gate:** Phase 0 tests green. Every existing config test still passes.

### Phase 2 — Migrate the 31 ad-hoc loaders (2-3 days)

- Replace direct `yaml.safe_load` on a `.dk` path with a registry read.
- `pipeline/auto.py:149` is the priority: it is the only unnormalized command
  entry point and the cause of the 2026-09-19 break.
- Modules whose `yaml.safe_load` targets something other than a `.dk` config
  file (agent config, pack manifests) are out of scope and stay.

**Gate:** no direct `yaml.safe_load` of a registered `.dk` path outside
`config/`. Enforced by a test that greps the tree.

### Phase 3 — `dkify config` and the doctor check (1-2 days)

- `dkify config get|set|validate|explain`.
- `doctor` check generated from the registry: every typed field resolves.
- `check.py` stops asserting mere existence of `extensions.yml`.

**Gate:** the dotted-`auto.yaml` fixture fails `dkify doctor` with a remedy.

### Phase 4 — Dead config (1 day)

- `extensions.yml`: implement `hooks.after_<phase>` against the existing
  pipeline phase boundaries, or remove from `scaffold/artifacts.py:46` and the
  seeded set. Decide in the PR; do not carry.
- `tags.yaml applies_to`: enforce in `tags/check.py` or delete from
  `tags/model.py:278`.
- CI check: a registry key with no reader fails the build.

**Gate:** no schema key without a reader.

### Phase 5 — State authority (3-4 days)

- `work_items` gains `actor`, `source` (`run` | `manual` | `reconcile`), and a
  per-feature `tasks_sha` row.
- Write-through in `pipeline/implement.py` and `pipeline/swarm.py`: the
  transition that completes, blocks or rolls back a task writes `work_items`
  and re-renders the checkbox together.
- Re-render reuses `_TASK_LINE`'s existing capture groups, preserving every
  byte outside `mark` (FR-017).
- Hand-edit detection: compare `tasks.md` hash to `tasks_sha` on load; a
  difference in a `mark` position becomes an operator verdict recorded with
  actor and timestamp, following `pipeline/auto.py:55 reconcile_phase`.
- `dkify store status`: drift report, both sides, remedy, non-zero exit.
- `ingest_work()` is retained as a repair tool only, documented as such.

**Gate:** after an implement run, `dkify implement status` is correct with no
intervening `dkify store ingest`. A hand tick and a ledger run never disagree
silently.

### Phase 6 — Migration and docs (1 day)

- `dkify upgrade` normalizes dotted `command-id` fields in project-owned config
  and reports each rewrite. This is the migration the 2.5.1 rename omitted.
- `docs/tech/config.md`: the registry, the precedence, the field types.
- `docs/unified-runtime.md`: correct the authority statement to D106.

**Gate:** upgrading a 2.4-era project rewrites its `auto.yaml` and says so.

## Risks

| Risk | Mitigation |
|---|---|
| The compatibility shim hides a migration that never finishes | Phase 2 gate is a tree-wide grep test, not a convention |
| Re-rendering `tasks.md` mangles a hand-formatted file | FR-017 + byte-preservation test on a fixture with unusual spacing |
| Hand-edit detection fires on an unrelated edit to the same file | Hash per task line, not per file, for the verdict path |
| Scope creeps into moving spec prose into SQLite | D112, NG-002 |

## Out of scope

Everything in NG-001..004. The runner split is [010](../010-runtime-split/).
The pack catalog is the hydrogen kit.
