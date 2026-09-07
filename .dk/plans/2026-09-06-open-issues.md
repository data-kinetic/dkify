# Open-Issue Resolution Plan — dkify

**Date**: 2026-09-06
**Author**: Orchestrator (Dkify)
**Source**: GitHub issues review (`data-kinetic/dkify`, 7 open) + codebase verification
**Status**: Plan

---

## Context

Following completion of feature `001-phase7-telemetry` (5 stages, 28 tasks, PRs #29/#30/#34/#35/#36 all merged and validated), a review of the open GitHub issues found a mix of **already-resolved**, **actionable dkify-side**, and **external/blocked** items. This plan triages each and sequences the actionable fixes.

One issue, **#38**, is the documented root cause of the two no-op-worker anomalies (B001/B002) hit during the orchestration — it is the highest-value fix.

---

## Triage summary

| Issue | Title | Classification | Action |
|---|---|---|---|
| **#38** | swarm never runs the gates (worktree venv) | Actionable — **high priority** | Fix (root cause of B001/B002) |
| **#37** | implement: commit carries previous task's checkbox | Actionable — medium | Fix (one-line move) |
| **#33** | graph task ids are `^T\d+` only | Actionable — low | Fix (distinct diagnostic) |
| **#32** | scaffold restores deleted seed file | Actionable — design decision | Decide + implement |
| **#26** | upgrade --adopt dead-ends without config.yaml | **Already resolved** (Stage 2, PR #30) | Verify + close |
| **#13** | telemetry exporter (blocked on dk-alchemy#1597) | **dkify-side done** (Stages 1–5) | Update/close, track external |
| **#28** | carbon-api authenticated e2e (T013) | External (carbon-side) | Out of dkify scope; note |

---

## Issue #38 — swarm never runs the gates (HIGH)

**What**: `run_swarm` (src/dkify/pipeline/swarm.py) has zero `load_gates`/`run_all` references. Worker merges happen on self-report. Worse, in a worktree `.dk/.venv` is absent (gitignored), so any gate resolving a tool under `.dk/.venv` exits **127** — "command not found" — which is indistinguishable from a real gate failure. Confirmed during this orchestration: every Stage 1–5 worker ledger entry recorded `gates: []`.

**Why it matters**: This is the exact root cause of B001 (T006 no-op worker recorded `done`) and B002 (T016 recorded `done` with `commit_sha: null`). The wave table showed ✓ for both; nothing enforced a real commit or a green gate.

**Fix**:
1. **Pass the venv through** — export `DK_VENV=<main checkout>/.dk/.venv` into the worker environment. `gate-changed.sh` and venv-spelled pytest gates already honour `DK_VENV` (verified: `templates/scripts/gate-changed.sh:28` uses `VENV_BIN="${DK_VENV:-.dk/.venv}/bin"`). This points the worktree at the project's one declared interpreter without relaxing anything.
2. **Run gates in the worktree before merging** — in `run_swarm`, after the worker completes, load gates from the worktree and run them (`gates_mod.load_gates` + `run_all` + `passed`). On failure: **do not merge**, keep the branch, report. This mirrors `implement`'s rollback-on-gate-failure (src/dkify/pipeline/implement.py:131-144). `WorkerOutcome.status` already has a `failed` member (swarm.py:45) that nothing currently sets from a gate result.
3. **Treat 127 distinctly** — decide whether a gate exiting 127 (env missing) is reported differently from a real failure, so "the check never ran" is visible rather than read as either red or green. Recommend: treat 127 as its own `GATE_NEVER_RAN` state (or at least record the exit code distinctly in the ledger `GateResult`).

**Files**: `src/dkify/pipeline/swarm.py`, `src/dkify/pipeline/gates.py` (distinct-127 handling), `tests/test_swarm.py` (new gate-in-worktree coverage).

**Acceptance**: A swarm worker whose work fails a gate is **not** merged and is reported. A worker in a worktree without a venv runs gates against `DK_VENV` (no 127). Ledger `gates` is non-empty for swarm workers. A no-op worker (no commit sha) is treated as failed, not merged.

---

## Issue #37 — implement commit carries previous task's checkbox (MEDIUM)

**What**: `implement_task` calls `gitops.commit` (implement.py:152) and **then** `mark_done` (implement.py:161). Since `gitops.commit` does `git add .`, task N's tick lands uncommitted and is swept into task N+1's commit. Net effect: each commit's `tasks.md` shows the *previous* task's box, the last task's tick is never committed (leaves tree dirty), and a rollback of task N un-ticks task N-1.

**Fix**: Move `mark_done` **before** `gitops.commit`:

```python
mark_done(root, feature, task_id)
sha = gitops.commit(root, f"{task_id}: {subject}\n\nRun-Id: {run.run_id}\n", author=COMMIT_AUTHOR)
```

**Side effect to check**: `run.files_touched = gitops.changed_files(root, pre_sha)` will now include `tasks.md` (arguably correct — the commit does touch it). Update the ledger assertion/tests accordingly.

**Files**: `src/dkify/pipeline/implement.py`, `tests/test_implement.py`.

**Acceptance**: Each task's commit contains only that task's checkbox. The final task's tick is committed (tree clean at end of run). Rolling back task N does not un-tick N-1.

---

## Issue #33 — graph suffixed task ids (LOW)

**What**: `src/dkify/graph/build.py:24` `_ID_RE = re.compile(r"^(?P<id>T\d+)\b")` — a `T033a` row isn't registered, and a later `[needs:T033a]` fails with `GRAPH-MISSING-DEP` naming a dependency that exists in the file. Misleading.

**Fix (option 2, recommended by issue + this plan)**: Keep ids numeric; add a distinct diagnostic when a row matches `^T\d+[a-z]` and is skipped:

> `T033a` is not a valid task id — ids are `T` plus digits. Renumber, or append.

Also consider a soft lint (not a hard failure) so an existing suffixed id degrades to a clear message rather than a wrong `GRAPH-MISSING-DEP`.

**Files**: `src/dkify/graph/build.py`, `tests/test_graph.py`.

**Acceptance**: A suffixed task id produces a diagnostic naming the row, not a `GRAPH-MISSING-DEP` pointing at a phantom dependency.

---

## Issue #32 — scaffold restores deleted seed file (DECISION)

**What**: `.dk/plane-bindings.yaml` is an unconditional member of `SEEDED_DK_ROOT` (artifacts.py:46) and `plan_status` tests absence before seeded-ness — so a deliberately-deleted seed is re-created by the next `init`/`upgrade`/`context refresh`. A project cannot decline a seed.

**Options**:
1. Gate the artifact on config (`plane-bindings.yaml` only when `plane.enabled` is true) — narrow, solves this instance.
2. **Seed tombstones** — record deliberate deletions in `.dk/manifest.json` so a removed seed stays removed. General fix; costs manifest schema change + tombstone-clearing decision. **This is the recommended option.**
3. Document status quo (seeds unconditional; empty rather than delete).

**Recommendation**: Option 2 (tombstones) — it fixes the general shape ("a project cannot decline a seed"), which the issue correctly identifies as the real problem. Design decision required before implementation.

**Files**: `src/dkify/scaffold/artifacts.py`, `src/dkify/scaffold/init.py`, `src/dkify/scaffold/upgrade.py`, `.dk/manifest.json` schema, `tests/test_scaffold.py`.

---

## Issue #26 — upgrade --adopt dead-end (ALREADY RESOLVED)

**What**: Was the on-ramp dead-end for a `.dk/` without `config.yaml` (bottom row of the hole table).

**Status**: **Resolved by Stage 2 (PR #30, T010–T014)**. Verified in code:
- `upgrade.py:241-262` now handles the "`.dk/` with no `config.yaml`" rocksteady shape — `--adopt` seeds a minimal config + manifest (writing nothing else); without `--adopt` it exits non-zero with a diagnosis naming the files `.dk/` contains and the next command; never routes to `init --force`.
- T011: `init --force` backs up non-scaffold files under `.dk/.upgrade-backup/NNN/` before writing.
- T012: doctor no longer recommends `--adopt` without `config.yaml` (branches on config presence).
- T013: restore-doc uses `dkify context refresh` (marker-aware), non-fatal per missing file.

**Action**: Verify against the rocksteady acceptance shape, then **close the issue** referencing PR #30.

---

## Issue #13 — telemetry exporter (dkify-side DONE; external blocker remains)

**What**: Was the exporter, blocked on dk-alchemy#1597.

**Status**: The **dkify-side** scope shipped across Stages 1–5: `project.py` (scrub_run/spans_from_run), `consent.py`, `exporter.py`/`outbox.py`, `flush.py`, `journal.py`, `events.py`, `auth.py` OTLP credentials, `telemetry enable|preview|audit|flush|status` CLI. Full suite 1553 passed. The only remaining gate is the **live enablement** (OTLP sink + harness delivery + Grafana acceptance), which is blocked on **dk-alchemy#1597** (tenancy partition) and the harness route no longer returning 404.

**Action**: Update #13 to reflect that the exporter is implemented and tested; keep it open **only** as a tracker for the external live-enablement work (flip OTLP consent after #1597, wire harness, live acceptance). Alternatively re-scope it to a post-#1597 enablement checklist.

---

## Issue #28 — carbon-api authenticated e2e (EXTERNAL)

**What**: Authenticated end-to-end run dispatch in staging, carbon-side (T013).

**Action**: Out of scope for the dkify repo. Note in the plan; track separately on the carbon side (no dkify code change required).

---

## Sequencing

| Order | Issue | Effort | Reason |
|---|---|---|---|
| 1 | **#38** swarm gates | M | Root cause of B001/B002; unblocks trustworthy swarm orchestration |
| 2 | **#37** checkbox ordering | S | Correctness of every implement run's history/rollback |
| 3 | **#26** close (resolved) | S | Housekeeping |
| 4 | **#13** update/close | S | Housekeeping |
| 5 | **#33** graph diagnostic | S | Developer UX |
| 6 | **#32** seed tombstones | M | Needs design decision first |

## Suggested execution

1. **Fix #38 + #37 together** (both are pipeline correctness; #38's gate work also touches `implement`'s shared `gates_mod` path) as a single "pipeline gating" change, behind a test that reproduces both the no-op-worker and checkbox-offset defects. Run through the stage flow (exec → swarm → verify → PR → CI → merge).
2. **Close #26, update #13** as housekeeping (verify acceptance first).
3. **Fix #33** (small, independent).
4. **Decide #32** (design) and implement tombstones if chosen.

---

## Execution status (2026-09-06)

| Issue | Status | Evidence |
|---|---|---|
| **#38 + #37** | **Resolved** | PR #39 merged `58e6bec` (gates in worktree + DK_VENV + no-op guard + tick-in-own-commit); issues closed with reference. Regression tests: no-op worker failed-not-merged, gate-failing worker not merged, checkbox-in-own-commit, rollback-doesn't-untick. |
| **#26** | **Resolved** (Stage 2) | Closed with reference to PR #30 `b54fd10`; acceptance criteria verified. |
| **#13** | **dkify-side shipped** | Re-scoped as post-dk-alchemy#1597 enablement tracker; still open. |
| **#33** | **Resolved** | PR #40 merged `c57d085` (GRAPH-TASK-ID-SUFFIX diagnostic); issue closed. |
| **#32** | **Resolved** | PR #41 merged `6420f63` (seed tombstones — option 2); issue closed with reference. 8 regression tests + manual E2E; full suite 1565 passed. |

---
*Generated by the dkify orchestrator. Author identity: Dkify by Data Kinetic.*
