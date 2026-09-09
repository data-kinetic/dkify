# Task Breakdown

**Branch**: feature/002-conductor-finalization
**Spec**: `.dk/specs/002-conductor-finalization/spec.md`
**Plan**: `.dk/specs/002-conductor-finalization/plan.md`

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [model:alias?] Description — `file/path.ext`
```

- `[ID]`: Sequential, zero-padded (T001, T002, ...). The padding is load-bearing: commit
  messages and the run ledger match on it.
- `[P]`: Parallelizable (different files, no dependencies)
- `[needs:T004,T007]`: Tasks that must finish first. Optional, and worth writing — it is
  the only DECLARED ordering signal the file has. Without it `dkify graph` can still infer
  that two tasks writing the same file conflict, but it cannot know that one must precede
  the other, and `dkify graph orphans` will say so.
- `[Story]`: User story reference (US1, US2, ...)
- `[model:alias]`: Optional explicit dispatch target (only when `.dk/distributor.yaml` exists). The router falls back to `routes.by_task_kind` and the phase label otherwise. Run `/dk.allocate` to auto-fill markers across the file.
- File paths in backticks for exact location

> **Dependencies are read by `dkify graph`**, which builds the wave plan `/dk.swarm`
> executes and answers "what breaks if I touch this file". It reads `[needs:]` and the
> backtick paths — so a task that declares neither is invisible to ordering. The prose
> "Dependencies & Execution Order" section below is for humans; the machine reads the rows.

> **Phase-label routing**: phase headings are matched verbatim against `routes.by_phase_label` in `distributor.yaml`. By default `User Story` → premium implementer; `Polish` → cheap docs-grade. Adjust the config or override per-task with `[model:alias]`.

> **Engine notes for this feature** (from `research.md` R1–R10): `src/dkify/pipeline/implement.py`
> is the single-file heart of G1–G5 — its tasks form a strict sequential chain (same file).
> The ledger schema drift gate (`tests/test_schemas.py`) forbids splitting C1's dataclass
> change from its `schemas/dk.run.v1.json` regeneration, so T002 and T005 both land in
> Phase 2. G6 (US-6) is tests + docs only — `graph/build.py` must show **zero diff** (R8).
> No `[model:alias]` markers: the distributor is OFF in this project.

## Phase 1 — Setup

*Project initialization, dependencies, configuration. Run first, sequentially.*

- [x] T001 Baseline verification — run `uv run pytest -q tests/test_implement_engine.py tests/test_graph.py tests/test_commands_catalog.py tests/test_goose.py tests/test_schemas.py` and record the baseline (expect **128 passed**, verified 2026-09-08); snapshot `dkify check` output on this repo and record the `dk.conductor` missing-recipe state (`dk.conductor.yaml` absent from `.goose/recipes/`) — `quickstart.md` §2, run-only task, no code changes

## Phase 2 — Foundational

*Blocking prerequisites for all user stories: the widened ledger record (C1). Every engine task downstream needs the new Outcome members and the index keys.*

- [x] T002 Widen the `Outcome` union with `deferred` / `interrupted` / `rejected` and add `blockers: list[str] = field(default_factory=list)` to `Run`; add the C1 unit test asserting the new union members and the `blockers` field — `src/dkify/ledger/schema.py`, `tests/test_implement_engine.py`
- [x] T003 [P] Add `task_id` and `feature` to the `index.jsonl` row in `Ledger._index` (values already exist on `Run`); the landed-query in T011/T012 tolerates old rows missing the keys (non-match, never an error); pin with an index-row-key unit test — `src/dkify/ledger/store.py`, `tests/test_implement_engine.py`
- [x] T004 [needs:T002] Copy `result.blockers` into `run.blockers` at the end of `run_headless` (today the agent's blockers never reach the record — `getattr(run, "blockers", [])` always reads `[]`); the copy happens when the run is finalized — `src/dkify/runtime/invoke.py`, `tests/test_implement_engine.py`
- [x] T005 [needs:T002,T003] Regenerate the committed dk.run.v1 schema (`uv run python -m dkify.schemas`) so `tests/test_schemas.py` drift gate passes with the widened union and `blockers` field; commit the regenerated file in the same change as T002 — `schemas/dk.run.v1.json`, `tests/test_schemas.py`

## Phase 3 — US-1: Preserve completed work when a task is deferred or blocked (P1)

*G1 — the work-loss fix (FR-001/002/003).*

- [x] T006 [US1] [needs:T002] Rename `_PIPELINE_ARTIFACT_DIRS` → module-public `PIPELINE_PATHS` (keep the underscore alias for existing importers); add `is_pipeline_path(rel) -> bool` and `real_diff(root, pre_sha) -> list[str]` — the single shared "real diff" predicate for FR-001 and FR-005 (Q1) — `src/dkify/pipeline/implement.py`
- [x] T007 [US1] [needs:T006] Rewrite the `blocked`/`deferred` branch of `implement_task`: on a real diff, `gitops.commit(..., author=COMMIT_AUTHOR, paths=real)` with subject `T0XX: <desc> (deferred)` + `Run-Id:` body, **no `mark_done`, no gates (Q2)**, then `run.commit_sha = sha`; record `run.outcome = "deferred"` and **remove the `rollback_scoped` call** (the G1 work-loss bug; pipeline paths are already protected); no real diff → no commit (FR-002, `commit` returns `None`); FR-003 falls out free (code half committed, gated half carried as sub-blocker); add G1 exit-gate tests: `test_deferred_task_with_a_diff_is_committed` (committed, attribution + Dkify trailer, row still `[ ]`, ledger `deferred` + sha, gates did **not** run) and `test_deferred_task_with_no_diff_makes_no_commit` — `src/dkify/pipeline/implement.py`, `tests/test_implement_engine.py`

## Phase 4 — US-2: Persist blocker notes across rollback (P1)

*G2 — FR-004.*

- [x] T008 [US2] [needs:T007,T004] Add `record_blockers(root, feature, blockers)` — idempotent append to `.dk/specs/<feature>/memory/blockers.md` keyed by identifier (`B\d+` extracted from each blocker string; missing id → generate `B<N+1>`; existing id → skip); call it from the `deferred` branch when `run.blockers` is non-empty and include the refs in `run.error` (e.g. `blocked by B001`); add `test_blockers_survive_a_scoped_rollback` (a later red task's rollback must not remove the entries — the file is a `PIPELINE_PATHS` prefix) and `test_blockers_append_is_idempotent_by_identifier` — `src/dkify/pipeline/implement.py`, `tests/test_implement_engine.py`

## Phase 5 — US-3: Reject a "done" result with no implementation (P1)

*G3 — empty-done rejection, FR-005/006/007.*

- [x] T009 [US3] [needs:T006] Parse the `[docs]` marker from the task row (`re.search(r"\[docs\]", description)`); expose the graph's `_PATH_RE` backtick grammar as a shared path-parse helper in `graph/build.py` and import it in `implement.py` so declared output paths (FR-006) reuse one grammar — `src/dkify/pipeline/implement.py`, `src/dkify/graph/build.py`
- [x] T010 [US3] [needs:T009] In the `done` branch, **before gates**: `touched = changed_files(root, pre_sha)`; if `not is_docs` and (`touched` all pipeline-only **or** a declared output path is absent from `touched`) → `rollback_scoped(keep=PIPELINE_PATHS)`, ledger `outcome = "rejected"` (Q5: before tick/commit, no sha), return `TaskOutcome(status="rejected")` with the reason/missing file; in `implement_feature` treat `rejected` as non-done in the parent-outcome rule (parent → `blocked`); add the `"rejected"` cell to `_MARK` in the CLI table; add `test_empty_done_is_rejected_not_ticked`, `test_docs_marked_row_is_allowed`, `test_missing_declared_output_is_rejected` — `src/dkify/pipeline/implement.py`, `src/dkify/implement_cli.py`, `tests/test_implement_engine.py`

## Phase 6 — US-4: Ground deferral decisions in ledger state (P2)

*G4 — FR-008.*

- [x] T011 [US4] [needs:T003] Add `task_state_summary(root, feature, exclude) -> str` — line-scan `index.jsonl` for `kind == "task"` + `feature`, latest record per task, render `T001 done (abc1234)` / `T003 deferred`; inject the block into `arguments` in `implement_task` (`f"{feature} {task_id}\n\nTask state (ledger):\n{summary}"`); no adapter changes; add `test_agent_context_carries_sibling_state` — a sibling the ledger shows `done` is cited as done, and the running task excludes itself — `src/dkify/pipeline/implement.py`, `tests/test_implement_engine.py`

## Phase 7 — US-5: Make batch interruption resumable and documented (P2)

*G5 — FR-009/010/014.*

- [x] T012 [US5] [needs:T011] Wrap the `implement_feature` task loop in `try/except KeyboardInterrupt` — on catch finalize the parent record (`outcome = "interrupted"` + `ended_at`), re-raise; add `landed_task_ids(root, feature)` (ledger `kind == "task"` + feature + outcome ∈ {`done`, `deferred`, `blocked`} — R3/Q3) and filter *after* the `only`/`stage` filters so re-running a `--task` list skips landed tasks, tick or no tick; in `cmd_implement` catch `KeyboardInterrupt`, print `Batch interrupted — run the same command to resume; completed tasks are skipped.`, exit 130, and print a landed-skip count; add `test_interrupted_batch_records_interrupted_parent` and `test_resume_rerun_skips_landed_tasks` (a deferred-but-unticked task does not re-execute and is counted exactly once) — `src/dkify/pipeline/implement.py`, `src/dkify/implement_cli.py`, `tests/test_implement_engine.py`
- [x] T013 [P] [US5] In the `dk.conductor.md` delegation table, name `--keep-going` as the recommended flag for long multi-task `implement` runs (FR-014) — `templates/commands/dk.conductor.md`

## Phase 8 — US-6: Support declared task dependency edges for waves (P3)

*G6 — FR-011. Tests + docs only; `graph/build.py` and `graph/model.py` must show zero diff (R8/Q4).*

- [x] T014 [P] [US6] Add G6 wave tests to `tests/test_graph.py`: `[needs:]`-declared edges constrain `Graph.waves()` (verify-before-trigger and test-before-code orderings land the dependency in an earlier wave); absent declarations leave waves unchanged; a declared edge to a missing task raises `GRAPH-MISSING-DEP`; a declared cycle raises `GRAPH-CYCLE` and `waves()` returns `[]` — `tests/test_graph.py`
- [x] T015 [US6] [needs:T013] Wording pass: `dk.conductor.md` `swarm` row — waves honor declared `[needs:]` edges; re-check `docs/user-guide/graph.md` and `docs/user-guide/swarm.md` state the same — `templates/commands/dk.conductor.md`, `docs/user-guide/graph.md`, `docs/user-guide/swarm.md`

## Phase 9 — US-7: Register the conductor in the command catalog (P1)

*FR-012/013.*

- [x] T016 [P] [US7] Render the goose recipe for this repo (`dkify upgrade`, which reconciles `templates/commands/` → `.goose/recipes/`) so `.goose/recipes/dk.conductor.yaml` exists; verify `dkify check` no longer reports it missing — `.goose/recipes/dk.conductor.yaml`
- [x] T017 [P] [US7] Pin registration with tests: `dk.conductor` resolves under the `dev` profile in `tests/test_commands_catalog.py`; `init --profile dev --ai goose` renders `.goose/recipes/dk.conductor.yaml` in `tests/test_goose.py` — `tests/test_commands_catalog.py`, `tests/test_goose.py`

## Phase 10 — Polish & Cross-Cutting

*Documentation, verification, cleanup.*

- [x] T018 [P] Update `templates/commands/dk.implement.md` agent docs: (a) a deferred/blocked report with a code half written gets that half committed by the engine; (b) code tasks must touch a real file — doc-only rows carry `[docs]`; (c) interrupted batches resume by re-running the same command — `templates/commands/dk.implement.md`
- [x] T019 [P] Document the `[docs]` marker in the Task Format section of `tasks-template.md` (FR-007) — `templates/scaffold/tasks-template.md`
- [x] T020 [P] Update `docs/user-guide/implement.md`: deferred-diff preservation (FR-001), the `rejected` outcome (FR-005/006), interrupted-resume semantics (FR-009/010), and the `[docs]` marker (FR-007) — `docs/user-guide/implement.md`
- [x] T021 Final verification — full suite green (`uv run pytest -q`); `dkify check` clean for `dk.conductor` on this repo; every agent commit carries the Dkify author + trailer block and no third-party tool trailers; update `.dk/memory/lessons.md` with any surprise — run-only, repo-wide

---

## Dependencies & Execution Order

```
Phase 1 (Setup) → Phase 2 (Foundation) → Phase 3+ (Stories) → Phase 10 (Polish)

Engine chain (one file, strictly sequential — src/dkify/pipeline/implement.py):
  T001 → T002 → T006 → T007 → T008 → T009 → T010 → T011 → T012 → T021
                └→ T003 ──→ T005 ─┐
                └→ T004 ──────────┘ (T008 needs T004)
                └→ T003 ──→ T011 (G4 needs the index keys)

Parallel opportunities:
  Wave B (after T002):     T003 ∥ T004                                 (store.py ∥ invoke.py)
  Wave C (after T002/T003): T005 ∥ T006                                (schemas/ ∥ implement.py)
  Independent pool (any wave after T001): [P] T013, T014, T016, T017,
      T018, T019, T020 — different files, no engine deps
  T015 follows T013 (same file dk.conductor.md)

Critical path: T001 → T002 → T006 → T007 → T008 → T009 → T010 → T011 → T012 → T021
  (9 sequential engine tasks; ~60% of the work is in implement.py by design — C2–C6)
```

## Implementation Strategy

- **MVP-first**: P1 stories land first — US-1 (G1, T006–T007) is the work-loss fix at the
  heart of the feature, followed by US-2 (G2 blockers), US-3 (G3 empty-done), then US-7
  (registration). P2 (US-4, US-5) and P3 (US-6) build on the same ledger foundation.
- **Recommended execution order**: T001 → T002 → (T003 ∥ T004) → (T005 ∥ T006, then the
  T007→T012 engine chain) with the independent pool (T013–T020) run in any available
  worker between waves — `/dk.swarm` handles this automatically from the `[needs:]` rows.
- **Schema consolidation for swarm**: the C1 ledger tasks (T002–T005) are all in Phase 2
  so `/dk.swarm` treats the dataclass change + schema regeneration as one foundation wave.
- **G6 (T014/T015) is deliberately cheap**: the wave machinery already exists — no
  `graph/` diff is allowed (the vertical-bar gate: `git diff --exit-code graph/` must be
  empty after T014).
- **Verification discipline** (lessons B001/B002/SEV-1): T007's preserved commit must
  carry the Dkify author + trailer; T008 pins blockers surviving a later red task's
  rollback; T010 rejects before the ledger/tree is polluted; T012 pins "no task executed
  twice" across a resume. Full `uv run pytest -q` + clean `dkify check` are the final gate
  (T021).

### Complexity per phase

| Phase | Tasks | Complexity | Notes |
|-------|-------|------------|-------|
| 1 — Setup | T001 | trivial | run-only baseline |
| 2 — Foundational | T002–T005 | low | additive schema, drift gate chains T002→T005 |
| 3 — US-1 (G1) | T006–T007 | **medium** | branch rewrite; attribution + no-gates invariants (FR-001/002) |
| 4 — US-2 (G2) | T008 | low–medium | idempotency by identifier + rollback survival |
| 5 — US-3 (G3) | T009–T010 | **medium** | most delicate acceptance criteria (FR-005/006/007, Q5) |
| 6 — US-4 (G4) | T011 | low | line-scan + arguments injection |
| 7 — US-5 (G5) | T012–T013 | low–medium | KeyboardInterrupt plumbing + landed filter |
| 8 — US-6 (G6) | T014–T015 | low | tests + wording only (R8) |
| 9 — US-7 | T016–T017 | low | render + pin; no engine change |
| 10 — Polish | T018–T021 | low | docs + final verification |

### Requirements coverage

| Requirement | Tasks |
|-------------|-------|
| FR-001 (deferred/blocked diff preserved, sha, no tick) | T006, T007 |
| FR-002 (no diff → no commit) | T007 |
| FR-003 (code half complete + sub-blocker) | T007, T008 |
| FR-004 (blockers survive rollback, by id) | T008 |
| FR-005 (empty done → rejected, before tick/commit) | T009, T010 |
| FR-006 (declared output absent → rejected) | T009, T010 |
| FR-007 (`[docs]` whitelist, per-task explicit) | T009, T019 |
| FR-008 (task-state summary in agent context) | T011 |
| FR-009 (interrupted parent outcome + resume line) | T012 |
| FR-010 (resume skips landed; no double execution) | T012 |
| FR-011 (declared `[needs:]` edges constrain waves; diagnostics) | T014, T015 |
| FR-012 (conductor listed by `dkify profile show`) | T016, T017 |
| FR-013 (recipe regeneration passes `dkify check`) | T016, T017 |
| FR-014 (`--keep-going` named in delegation docs) | T013 |
| FR-015 (all pipeline changes unit-tested) | T002–T012, T021 |

### Success criteria mapping

| Criterion | Verified by |
|-----------|-------------|
| SC-001 (no completed work lost to defer/rollback) | T007 (commit + sha) + T008 (blockers survive later rollback) |
| SC-002 (blockers.md present after run incl. rollback) | T008 |
| SC-003 (no empty-done recorded) | T010 |
| SC-004 (deferral never cites done sibling as pending) | T011 |
| SC-005 (interrupted batch resumes without loss) | T012 |
| SC-006 (waves respect declared edges) | T014 |
| SC-007 (profile show lists conductor; check passes) | T016, T017 |
| SC-008 (G1/G2/G3 changes ship with unit tests) | T007, T008, T010, T021 |