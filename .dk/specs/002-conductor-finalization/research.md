# Phase 0 — Research

> Decisions for unresolved technical questions. Each entry: Decision, Rationale,
> Alternatives considered. Most `[NEEDS RESEARCH]` slots in the Technical Context
> were already answered by the live harness (the six gaps were observed in a real
> delivery), so research here is narrow: the six questions the spec's clarification
> sessions resolved are turned into concrete code-level decisions against the
> actual codebase.

## R1 — "Real diff" predicate (Q1)

- **Decision**: One shared predicate. `_PIPELINE_ARTIFACT_DIRS` in
  `src/dkify/pipeline/implement.py` becomes module-public `PIPELINE_PATHS`, and two
  helpers are added beside it: `is_pipeline_path(rel: str) -> bool` (a path is under a
  prefix) and `real_diff(root, pre_sha) -> list[str]` (touched files *outside* the
  prefixes). Both the deferred-diff commit (FR-001) and the empty-done rejection
  (FR-005) call `real_diff`/`is_pipeline_path`, so the two paths cannot disagree.
- **Rationale**: The predicate already exists and already encodes the pipeline-artifact
  split that SEV-1 taught the project. Reusing it means one edit site.
- **Alternatives considered**: (b) separate hardcoded lists per path — two lists drift,
  exactly the failure Q1 names; (c) extension heuristic (.py/.ts) — a doc-heavy feature
  would be "no code" forever.

## R2 — What rides in a deferred/blocked commit, and are gates run (Q2)

- **Decision**: On `deferred`/`blocked` with a real diff: `gitops.commit(..., paths=real)`
  — only non-pipeline files, no `mark_done`, no gates — then `run.commit_sha = sha`,
  `run.outcome = "deferred"` (agent `blocked` maps to ledger `deferred`, preserving the
  existing pinned behavior in `test_a_blocked_task_is_deferred_not_ticked_and_not_committed`
  minus the "not committed" half), `ledger.save`. No rollback runs on this path: pipeline
  artifacts must survive (G2) and the real files are now HEAD. FR-002 is free — `commit`
  returns `None` when nothing is staged.
- **Rationale**: Gates on a defer path are meaningless (Q2's own argument: the external
  blocker is *why* the task did not finish). The current `rollback_scoped` call on this
  branch is the exact work-loss bug G1 names — it is removed.
- **Alternatives considered**: (b) commit everything including pipeline files — pollutes
  the commit with notes/task edits and races the unticked-row contract; (c) run gates
  then commit — wasted work against an open external gate.

## R3 — "Landed" for resume is read from the ledger (Q3)

- **Decision**: A task is *landed* iff the ledger holds a `kind == "task"` record with
  `feature == <this feature>` and `outcome in {"done", "deferred", "blocked"}`. A helper
  `landed_task_ids(root, feature) -> set[str]` in `pipeline/implement.py` feeds the
  resume filter in `implement_feature`. The index row gains `task_id` and `feature`
  fields (currently absent) so the query is a single line-scan, matching how
  `implement status` already uses `Ledger.index()`.
- **Rationale**: `[x]` cannot mark a deferred task landed (it is never ticked), so the
  tick alone would re-execute deferred tasks on resume — violating "no task executed
  twice". The ledger is already declared the record (`implement.py` module docstring).
- **Alternatives considered**: (b) a `[~]` tick marker — marker syntax churn across
  every writer of tasks.md; (c) re-execute deferred tasks on resume — explicit
  violation of FR-010.

## R4 — Channel for the G4 task-state summary

- **Decision**: `implement_task` appends a `Task state (ledger):` block to the
  `arguments` string it hands the invocation, after `<feature> <task_id>`. The summary
  is built by `task_state_summary(root, feature, exclude=task_id)` from the ledger
  (`T001 done (abc1234)`, `T003 deferred`, …). Every adapter already renders
  `arguments` (`$ARGUMENTS` / `{{ arguments }}`), so no adapter changes.
- **Rationale**: Testable at the `FakeAgent` boundary (assert on the received
  `arguments`), agent-neutral by construction, and zero-risk to the seven adapters.
- **Alternatives considered**: (b) a new `brief` field on `InvocationSpec` + per-adapter
  rendering — seven adapters touched for one command's benefit; (c) a scratch file under
  `FEATURE_DIR/memory/` — adds a write/remove dance and can leak into committed state.

## R5 — Blocker-note persistence (G2)

- **Decision**: `implement_task` on `deferred`/`blocked` calls
  `record_blockers(root, feature, run.blockers)` which appends entries to the canonical
  `FEATURE_DIR/memory/blockers.md` (i.e. `.dk/specs/<feature>/memory/blockers.md`),
  keyed by identifier (`B001`, `B002`, …) and idempotent (existing identifier → skip).
  `Run` gains a `blockers: list[str]` field and `run_headless` copies `result.blockers`
  into it (today the agent's blockers never reach the Run record — `getattr(run,
  "blockers", [])` always returned `[]`). The file is under `.dk/specs/`, a
  `PIPELINE_PATHS` prefix, so any scoped rollback already keeps it — the tests pin that
  guarantee.
- **Rationale**: The harness writing the file is stronger than trusting the agent to
  have written it in the right place (the 009 agent claimed B001 was recorded when
  `blockers.md` was empty). Idempotent by identifier so a resume cannot duplicate rows.
- **Alternatives considered**: teaching `rollback_scoped` to special-case the file —
  redundant with the existing prefix and makes the git primitive know about features;
  parsing blockers out of result JSON by hand on every run — the exact re-derivation
  cost the FR removes.

## R6 — Empty-done rejection and the doc-only whitelist (Q5)

- **Decision**: Reject **before** tick/commit. In the `done` branch, before gates:
  compute `touched = changed_files(root, pre_sha)`; `is_docs = "[docs]" in row`; if
  `not is_docs and touched and all(is_pipeline_path(t) for t in touched)` → record
  ledger outcome `rejected` (new union member), `rollback_scoped(keep=PIPELINE_PATHS)`,
  no tick, `TaskOutcome(status="rejected")`, detail naming the reason. FR-006: the row's
  backtick paths (parsed with the graph's `_PATH_RE` grammar, re-exposed for reuse) are
  the declared expected outputs; a declared path absent from `touched` → same rejection
  naming the missing file. The `[docs]` marker lives in the tasks.md row
  (`- [ ] T004 [docs] Polish docs — `docs/x.md``) and is documented in
  `tasks-template.md`.
- **Rationale**: Q5's (a): rejection before the ledger/tree is polluted, and a
  per-task explicit marker cannot launder a code task.
- **Alternatives considered**: (b) commit-then-untick — leaves a false "done" in git
  history and the ledger; (c) global config whitelist — one broad switch that *would*
  launder code tasks eventually.

## R7 — Interrupted batches (G5)

- **Decision**: `implement_feature` wraps its task loop in `try/except KeyboardInterrupt`;
  on catch it finalizes the parent record with `outcome="interrupted"` and `ended_at`,
  then re-raises. `cmd_implement` (CLI) catches it, prints the explicit resume line —
  `Batch interrupted — run the same command to resume; completed tasks are skipped.`
  — and exits 130. FR-010's skip is R3's landed filter applied in `implement_feature`
  *after* `only`/`stage` filtering, so an interrupted `--task` list is safe to re-run
  verbatim. SIGTERM is out of scope (no portable pre-3.14 handler worth the risk);
  the parent record for a SIGKILL stays `no_result` exactly as today, and the resume
  instruction also appears in `implement_cli`'s help text.
- **Rationale**: The ledger needs the outcome to say `interrupted` (FR-009) and the
  resume guarantee falls out of R3 with no second mechanism.
- **Alternatives considered**: a dedicated `BatchInterrupted` exception type — more
  surface than `KeyboardInterrupt` catch for the same behavior; signal handlers for
  SIGTERM — platform variance for a case where the operator can already re-run safely.

## R8 — G6 scope (Q4)

- **Decision**: No new wave engine. `graph/build.py` already parses `[needs:…]` into
  declared `depends-on` edges, `Graph.waves()` already topologically orders and returns
  `[]` on cycles, and `GRAPH-MISSING-DEP`/`GRAPH-CYCLE` diagnostics already surface
  invalid declared edges. The work is: (1) tests pinning that declared edges constrain
  waves (verify-before-trigger, test-before-code orderings) and that absent declarations
  leave waves unchanged; (2) wording in `dk.conductor.md`'s delegation table so the
  conductor's `swarm` row says waves honor declared `[needs:]` edges.
- **Rationale**: Q4's option (a) — the behavior exists, the trust in it does not.
- **Alternatives considered**: (b) a new wave engine — replaces working machinery;
  (c) nothing — leaves the observed 009 mis-scheduling unfixed in the docs/tests.

## R9 — Command registration (FR-012/FR-013)

- **Decision**: `templates/commands/dk.conductor.md` is already a catalog member with
  `profiles: [dev, full]`; `dkify profile show` already lists it (verified live).
  The live gap is `.goose/recipes/dk.conductor.yaml` missing in this project, which
  `dkify check` reports. The fix is `dkify upgrade` (or `init --force`) to render the
  recipe for the configured agents; regression tests pin catalog membership under `dev`
  and recipe generation under goose.
- **Rationale**: Registration is declarative by frontmatter (the module docstring's
  whole point); the only movable part is the rendered per-agent copy.
- **Alternatives considered**: hand-writing `.goose/recipes/dk.conductor.yaml` — the
  file is a rendered artifact; editing it by hand guarantees divergence on the next
  upgrade.

## R10 — Infrastructure notes (no research needed, recorded)

- Language/runtime: Python ≥3.11, package `dkify` (uv-managed, hatchling build).
- Test runner: `uv run pytest` (repo) — the `make test` / `.dk/.venv` path is the
  *scaffold's* convention, not this repo's.
- CI: GitHub Actions pytest matrix (3.11/3.13/3.14) — new tests must not need Docker
  (no `live` markers).
- Baseline: the five test files this feature touches pass today (128 passed, 2026-09-08).