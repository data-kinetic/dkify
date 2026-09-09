# Implementation Plan

**Branch**: feature/002-conductor-finalization
**Date**: 2026-09-08
**Spec**: `.dk/specs/002-conductor-finalization/spec.md`

## Summary

**Primary requirement**: Finalize `dk.conductor` into the command catalog and ship the
six harness gaps (G1–G6) observed on the 009 delivery — preserve completed work on
deferred/blocked tasks, keep blocker notes through rollback, reject empty "done"
results, inject ledger state into agent context, make interrupted batches resumable,
and make wave scheduling honor declared dependencies.
**Technical approach**: Six targeted changes to the existing gated-task engine and
graph, reusing the harness's own primitives (`rollback_scoped`, `gitops.commit(paths=)`,
ledger, `[needs:]` parsing) rather than inventing new machinery. The commit/gate/rollback
mechanism is untouched — only outcome handling and state preservation change.

## Technical Context

| Dimension | Value |
|-----------|-------|
| Language/Version | Python ≥ 3.11 (repo runs 3.12 locally; CI matrix 3.11/3.13/3.14) |
| Primary Dependencies | typer, pyyaml, tomli-w, rich (runtime); pytest (dev) — no new deps |
| Storage | project-local filesystem: `.dk/runs/` ledger (JSON + index.jsonl), `.dk/graph/graph.json`, `.dk/specs/<feature>/` markdown |
| Testing Framework | pytest via `uv run pytest`; CliRunner + FakeAgent black-box pattern |
| Target Platform | CLI tool (`dkify`), installed as a wheel (hatchling) |
| Project Type | library / CLI (spec-driven delivery harness) |
| Performance Goals | G4's ledger summary is a line-scan over `index.jsonl`; no network, no per-task subprocess added |
| Constraints | Ledger is append-only `[IMMUT]`; agent commits must carry Dkify attribution + trailer; no changes to the commit/gate mechanism itself; `[docs]` whitelist must stay per-task and explicit |
| Scale/Scope | One feature; 7 user stories, 15 FRs; six pipeline changes, all unit-tested (FR-015) |

## Constitution Check

No `.dk/memory/constitution.md` exists — this gate is N/A (the standing principles in
`.dk/memory/principles.md` govern; see Constraints above).

## Project Structure

The change is surgical — no new modules, no new top-level dirs. Files touched, grouped
by concern:

```
src/dkify/
├── ledger/
│   ├── schema.py            # Outcome union += deferred/interrupted/rejected; Run.blockers
│   └── store.py             # index.jsonl rows += task_id, feature (for the landed query)
├── runtime/
│   └── invoke.py            # run_headless: copy result.blockers -> run.blockers
├── pipeline/
│   ├── implement.py         # ★ the heart (G1/G2/G3/G4/G5):
│   │                        #   PIPELINE_PATHS + real_diff()/is_pipeline_path()  (Q1)
│   │                        #   deferred/blocked: commit real diff, no tick/gates  (G1)
│   │                        #   record_blockers() idempotent -> memory/blockers.md (G2)
│   │                        #   done: pipeline-only or missing declared path -> rejected (G3)
│   │                        #   task_state_summary() -> arguments injection         (G4)
│   │                        #   landed filter + KeyboardInterrupt -> interrupted      (G5)
│   ├── gitops.py            # unchanged (commit(paths=) already exists); helper additions only if
│   │                        #   the discard-leftovers case needs one (see Plan note p.1)
│   └── (no changes)         # gates.py, stage.py, swarm.py, auto.py untouched
├── implement_cli.py         # rejected mark in _MARK; interrupted resume line; landed-skip count
└── graph/                   # NO engine changes (G6 = tests + docs per Q4)

templates/
├── commands/
│   ├── dk.conductor.md      # delegation table: --keep-going (FR-014); swarm row: [needs:] honored
│   └── dk.implement.md      # agent docs: deferred-diff preservation, [docs] marker, resume
└── scaffold/
    └── tasks-template.md    # Task Format: document the [docs] marker (FR-007)

docs/user-guide/
├── implement.md             # deferred/blocked diff preservation, rejected, interrupted resume
├── graph.md                 # declared [needs:] constrains waves (if not already stated)
└── swarm.md                 # waves honor declared edges (verify wording)

tests/
├── test_implement_engine.py # FR-015 suite: G1/G2/G3/G4/G5 cases (see Testing strategy)
├── test_graph.py            # G6: declared-edge wave ordering, diagnostics
├── test_goose.py            # recipe regeneration for dk.conductor (FR-013)
├── test_commands_catalog.py # dk.conductor in dev profile (FR-012)
└── test_schemas.py          # regenerated dk.run.v1 schema drift gate passes

schemas/
└── dk.run.v1.json           # REGENERATED (python -m dkify.schemas) with the widened union
```

## Phase 0 — Research

Complete — see `research.md` (R1–R10), written against the live code, resolving every
question the spec's Clarifications left open (Q1–Q5) at the code level.

## Phase 1 — Design

Artifacts in the feature dir:

- **`data-model.md`** — Task outcome, ledger run record, blocker, task dependency edge,
  task-state summary: fields, invariants, transitions, migration notes.
- **`contracts/contract-run-record.md`** — the widened `dk.run.v1` record contract.
- **`contracts/contract-outcome-handling.md`** — the per-outcome decision matrix
  (`implement_task`) that G1/G2/G3 must enforce.
- **`quickstart.md`** — setup, file map, feedback loops, interactive exercises.

## Component Breakdown

Dependency order (each step is testable before the next begins):

### C1 — Ledger foundation (prereq for everything else)

- **C1.1** `ledger/schema.py`: widen `Outcome` with `deferred`, `interrupted`,
  `rejected`; add `blockers: list[str] = field(default_factory=list)` to `Run`.
- **C1.2** `ledger/store.py`: include `task_id` and `feature` in index rows.
- **C1.3** `runtime/invoke.py`: `run.blockers = result.blockers` in `run_headless`
  (today the agent's blockers never reach the record).
- **C1.4** Regenerate `schemas/dk.run.v1.json` (`uv run python -m dkify.schemas`) and
  commit with the code change to keep the drift gate green.
- **Exit gate**: `uv run pytest tests/test_schemas.py tests/test_telemetry_schema.py -q`
  green; a tiny unit test asserts the new union members and the `blockers` field.

### C2 — G1: deferred/blocked diff preservation (FR-001/002/003)

- **C2.1** Rename `_PIPELINE_ARTIFACT_DIRS` → module-public `PIPELINE_PATHS` (keep the
  underscore alias for any external importer); add `is_pipeline_path(rel) -> bool` and
  `real_diff(root, pre_sha) -> list[str]` (Q1's shared predicate).
- **C2.2** Rewrite the `blocked`/`deferred` branch of `implement_task`:
  1. `real = real_diff(root, pre_sha)`
  2. if `real`: `sha = gitops.commit(root, f"{task_id}: {subject} (deferred)\n\nRun-Id: {run_id}\n", author=COMMIT_AUTHOR, paths=real)` — **no `mark_done`, no gates**; then `run.commit_sha = sha`.
  3. record `run.outcome = "deferred"` (agent `blocked` maps here, unchanged), `run.error`
     = blocker refs or the existing message.
  4. **Remove the `rollback_scoped` call** — it is the work-loss bug; pipeline paths are
     already protected, real files are now HEAD.
  5. FR-003 falls out free: a task reporting the code half complete + gated half as
     sub-blocker commits the code half and carries the blocker.
- **Exit gate**: `test_deferred_task_with_a_diff_is_committed` — real diff committed with
  correct attribution/trailer, row unticked, ledger outcome `deferred` + `commit_sha`,
  and a `false` gate did **not** run (green/red irrelevant on this path);
  `test_deferred_task_with_no_diff_makes_no_commit` (tip unchanged).

### C3 — G2: blocker note persistence (FR-004)

- **C3.1** `record_blockers(root, feature, blockers: list[str])` — appends entries to
  `.dk/specs/<feature>/memory/blockers.md`, **by identifier**, skipping existing ids
  (idempotent). Identifier = leading `B\d+` in each blocker string; none → generate
  `B<N+1>` from the file.
- **C3.2** Call it from the `deferred`/`blocked` branch when `run.blockers` is
  non-empty; include the refs in `run.error` (e.g. `blocked by B001`).
- **C3.3** Regression: blockers.md **survives** a scoped rollback triggered by a later
  red task (the file's prefix is protected) — extend the SEV-1 test's sibling.
- **Exit gate**: `test_blockers_survive_a_scoped_rollback` +
  `test_blockers_append_is_idempotent_by_identifier`.

### C4 — G3: reject empty-code "done" (FR-005/006/007)

- **C4.1** Parse the `[docs]` marker from the task row (`re.search(r"\[docs\]", description)`).
- **C4.2** Parse declared output paths from the row's backtick spans (reuse the graph's
  `_PATH_RE` grammar — expose a shared helper in `graph/build.py`, import in
  `implement.py`).
- **C4.3** In the `done` branch, before gates: `touched = changed_files(root, pre_sha)`;
  if `not is_docs` and (`touched` non-empty and all pipeline-only **or** a declared path
  absent from `touched`) → `rollback_scoped(keep=PIPELINE_PATHS)`, ledger `outcome =
  "rejected"`, `TaskOutcome(status="rejected")`, detail naming the reason/missing file.
  No tick, no commit (Q5).
- **C4.4** `implement_feature`: treat `rejected` as non-done in the parent-outcome rule
  (parent → `blocked`); `implement_cli._MARK` gains a `rejected` cell.
- **Exit gate**: `test_empty_done_is_rejected_not_ticked`; `test_docs_marked_row_is_allowed`;
  `test_missing_declared_output_is_rejected`.

### C5 — G4: ledger task-state in agent context (FR-008)

- **C5.1** `task_state_summary(root, feature, exclude) -> str` — line-scan `index.jsonl`
  for `kind == "task"` + `feature`, latest record per task, render
  `T001 done (abc1234)` / `T003 deferred`.
- **C5.2** In `implement_task`, inject the block into `arguments`:
  `f"{feature} {task_id}\n\nTask state (ledger):\n{summary}"`. No adapter changes (R4).
- **Exit gate**: `test_agent_context_carries_sibling_state` — FakeAgent receives the
  summary; a sibling the ledger shows `done` is cited as done.

### C6 — G5: interrupted batches are resumable (FR-009/010/014)

- **C6.1** `implement_feature`: wrap the loop in `try/except KeyboardInterrupt`; on
  catch, finalize the parent record (`outcome="interrupted"`, `ended_at`), re-raise.
- **C6.2** `landed_task_ids(root, feature)` (R3) + filter in `implement_feature`
  *after* `only`/`stage` filtering — landed (`done`/`deferred`/`blocked` in the ledger)
  tasks do not re-execute, tick or no tick.
- **C6.3** `cmd_implement`: catch `KeyboardInterrupt`, print the resume line —
  "Batch interrupted — run the same command to resume; completed tasks are skipped." —
  exit 130; print a landed-skip count when the filter removed tasks.
- **C6.4** `templates/commands/dk.conductor.md` delegation table: the `implement`
  row names `--keep-going` for long multi-task runs (FR-014).
- **Exit gate**: `test_interrupted_batch_records_interrupted_parent`;
  `test_resume_rerun_skips_landed_tasks` (deferred-but-unticked task does not
  re-execute and is counted exactly once across two runs).

### C7 — G6: declared dependency edges for waves (FR-011)

- **C7.1** Tests only (Q4/R8): `[needs:]`-declared edges constrain `Graph.waves()`
  (verify-before-trigger, test-before-code orderings); absent declarations leave waves
  unchanged; declared edge to a missing task → `GRAPH-MISSING-DEP`; declared cycle →
  `GRAPH-CYCLE` and no waves.
- **C7.2** Wording: `dk.conductor.md` `swarm` row — waves honor declared `[needs:]`
  edges; user-guide graph/swarm pages re-checked.
- **Exit gate**: G6 tests green; no diff in `graph/build.py` or `graph/model.py`.

### C8 — Registration & docs (FR-012/013/015, G-docs)

- **C8.1** Regenerate the rendered command copies in *this* repo: `dkify upgrade` (or
  the scaffold render path) creates `.goose/recipes/dk.conductor.yaml`; verify
  `dkify check` no longer reports it missing.
- **C8.2** `tests/test_commands_catalog.py`: `dk.conductor` ∈ dev-profile resolve;
  `tests/test_goose.py`: `init --profile dev --ai goose` renders
  `.goose/recipes/dk.conductor.yaml`.
- **C8.3** `templates/commands/dk.implement.md`: tell the agent (a) a deferred/blocked
  report with a code half written will have that half committed by the engine; (b) code
  tasks must touch a real file — doc-only rows carry `[docs]`; (c) interrupted batches
  are resumed by re-running the same command.
- **C8.4** `templates/scaffold/tasks-template.md`: document `[docs]` in Task Format.
- **C8.5** `docs/user-guide/implement.md`: deferred-diff preservation, `rejected`
  outcome, interrupted-resume semantics, `[docs]` marker.
- **Exit gate**: full `uv run pytest -q` green; `dkify check` clean for `dk.conductor`.

## Testing Strategy

- **Pattern**: the existing `FakeAgent` (writes files → reports an outcome → saves a Run)
  plus CliRunner, in throwaway git repos (`tests/test_implement_engine.py`'s `project`
  fixture). New cases extend that fixture — no new harness needed.
- **FR-015 suite** (all six pipeline gaps, in `test_implement_engine.py`):
  - G1: deferred-with-diff → committed, unticked, `deferred`+sha, no gates; deferred-no-diff
    → no commit; attribution/trailer assertions on the preserved commit.
  - G2: blockers.md populated and surviving a later scoped rollback; idempotent append.
  - G3: empty-done → `rejected` (no tick/commit); `[docs]` whitelist → `done`;
    missing declared output → `rejected`.
  - G4: agent arguments carry the ledger summary; sibling `done` cited as done.
  - G5: KeyboardInterrupt → parent `interrupted`; resume skips landed tasks; no task
    executed twice.
  - C1: ledger schema (union members, `blockers` field, index row keys).
- **G6 graph tests** (`test_graph.py`): declared-edge wave ordering + diagnostics —
  pure functions, no repos.
- **Registration tests**: catalog membership under `dev`; goose recipe generation.
- **CI**: the existing GitHub Actions matrix runs the whole suite; new tests are plain
  pytest (no `live` markers) so they run on all three Pythons and in the wheel-install
  job unchanged.

## Deployment Approach

1. **Ship**: one PR on `feature/002-conductor-finalization` → `main`, containing C1–C8
   (code, template, doc, schema-regeneration, and tests together — the schema drift gate
   forbids splitting C1 from its JSON).
2. **Release**: normal dkify wheel publish (hatchling). No server, no migration — the
   ledger changes are JSON additives that old readers ignore.
3. **Existing projects**: `dkify upgrade` reconciles rendered command files
   (`templates/*` → `.dk/commands/`, `.goose/recipes/`) through the manifest-governed
   refresh path, which is what regenerates `.goose/recipes/dk.conductor.yaml` — the same
   mechanism `dkify check` verifies (FR-013). A stale `.dk/commands/dk.implement.md` in
   the wild updates via the same path.
4. **Behavior rollover**: already-in-flight features keep their ledgers; new runs get
   the widened outcomes. The `rejected`/`deferred-with-sha` semantics only apply to runs
   started after this lands.
5. **Follow-up (explicitly out of scope, tracked in spec)**: G6 behavior is shipped as
   tests + docs because the machinery exists; if a future feature needs richer
   dependency semantics (`blocked_by` beyond the graph's control), it is a separate
   spec.

## Complexity Tracking

| Area | Violation | Justification | Approved By |
|------|-----------|---------------|-------------|
| `Run` dataclass gains a field + index row keys | `dk.run.v1` JSON schema regenerated in the same change | Drift gate keeps the artifacts consistent; additive field, no reads break | spec FR-009/FR-010/FR-015 |
| Agent context injected via `arguments` rather than a dedicated field | mild coupling of command args to engine-injected state | Zero adapter churn; visible to every agent; testable at the FakeAgent seam (R4) | spec FR-008 |
| `rollback_scoped` removed from the defer path | rollback no longer runs on deferred/blocked tasks | G1's whole point: the completed half must survive; pipeline dirs are already protected by `PIPELINE_PATHS` keep (R2) | spec FR-001/FR-002/Q2 |