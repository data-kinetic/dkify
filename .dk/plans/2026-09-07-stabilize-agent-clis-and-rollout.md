# Stabilize & Performance-Harden dkify Across All Agent CLIs

**Date**: 2026-09-07
**Author**: Goose (review + plan)
**Status**: Plan
**Sources**: this rollout's incidents (feature 002), `memory/blockers.md` (B002–B011),
`memory/lessons.md`, `fix/scaffold-gates-and-runtime` origin branch, dk-alchemy `D-MT-01`
(PR #1706) + `#1705`, `.dk/plans/2026-09-06-open-issues.md` (issue #38/#37/#33 lineage)

---

## 0. TL;DR

The rollout of `feature/002-telemetry-flip-on` surfaced **one catastrophic, safety-first
defect** — a gate failure triggers a rollback that DELETES the untracked pipeline artifacts
that generated the task list in the first place — plus a cluster of correctness,
cross-CLI‑portability, and performance gaps. Reviewer-grade good news: the root causes are
*already half-fixed* in an unmerged origin branch (`fix/scaffold-gates-and-runtime`) and the
hard external blocker (dk-alchemy#1705 / G2) has a **partial upstream resolution already
merged** (D-MT-01, PR #1706) that dkify's own plan identified as the likely path.

This plan stabilizes dkify, then improves throughput, across every agent runtime (claude,
codex, goose, cursor, gemini, qwen, opencode).

---

## 1. Issues, grouped by severity

### SEV-1 — Rollback deletes untracked pipeline state (the incident)

- **Symptom**: `dkify implement run` on T001 → `ruff` gate exit 127 → rollback ran
  `git reset --hard` + `git clean -fd` →
  **deleted `.dk/specs/002-telemetry-flip-on/*` (spec, plan, tasks, contracts, memory),
  `.dk/graph/graph.json`, `.dk/memory/*` edits, `.dk/bugs/`, `.dk/packs/`, `Makefile`** — all
  untracked because `dk.auto` runs the spec/plan/tasks phases but never commits them.
- **Root cause**: `gitops.rollback_to()` (`git reset --hard <pre_sha>` + `clean -fd`) assumes
  the only uncommitted state is *this task's* changes. Untrue when the tree also holds
  pipeline artifacts + prior features' memory. There is no safety net between "untracked
  planning output" and "rollback".
- **Impact**: one red gate destroys the entire feature's plan. Recovery required
  reconstructing artifacts byte-for-byte from the goose session DB.
- **Fix immediately** (P0):
  - `dk.auto` (and each phase) should **commit planning artifacts** (spec/plan/tasks/graph +
    the memory edits) at the natural phase boundary — they are load-bearing inputs, not
    scratch. This is what `gitops` already does for task commits; the plan phases lack it.
  - `rollback_to` should **stash/refuse** when sandbox==rollback scope is violated: take a
    verify + confirm path, or restrict the clean to files the task actually touched
    (`run.files_touched`), never `git clean -fd` on the whole tree.

### SEV-2 — Gate exits 127 in the venv (gate "never ran" ≠ "failed")

- **Symptom**: `ruff/mypy/pytest` under `.dk/.venv` not on `PATH` in the gate subprocess →
  every gate `exit 127`; the task was treated as unverified-and-rolled-back.
- **Root cause**: `implement.run_all(specs, root)` was called with **no `env`**, so the venv
  was invisible; `swarm.py` already solved this via `DK_VENV`+`PATH` (issue #38) — implement
  did not. **Also the default `.dk/gates.yaml` template runs `ruff check .`/`mypy --strict
  src/` repo-wide, which cannot pass at HEAD (1191 ruff, 371 mypy errors) → "a gate that
  cannot go green is a gate that gets waived."**
- **Status**: I applied the venv fix (e3c6512) and set gates → pytest-only (matching CI).
  **However** an **unmerged origin branch `fix/scaffold-gates-and-runtime` (68af09a)** already
  implements the *better* solution: `templates/scripts/gate-changed.sh` scopes ruff/mypy to
  the files a task changed, and `DK_VENV` is honored there. That branch is a strictly
  stronger fix than my pytest-only change. **Recommendation**: land that branch, then rebase
  my `e3c6512` gate change onto it (or adopt its approach) so we get lint/type *on the diff*
  without dropping verification.

### SEV-3 — Ledger says done, tree says not (T021–T030)

- **Symptom**: 30/30 tasks ticked `[x]`, but `config.py` still ships `otlp.enabled: False`, no
  doctor live-state, no close-out. The implementing agents themselves recorded B002–B011
  **refusing to fabricate the gated work**, yet the ledger rows show `done` (only
  `tasks.md`/blockers changed).
- **Root cause 1 (engine)**: `implement_task` ticks done + commits whenever the agent exits 0
  and gates pass — there is **no check that the task produced ITS declared artifact**
  (e.g., `config.py` changed). A "blocked" agent still leaves the row done.
- **Root cause 2 (correctness)**: those tasks were legitimately blocked on the G2 gate
  (dk-alchemy#1705) and on the missing T021 flip. They should have been `⏸ deferred`, not
  `done`. The pipeline has no honest "deferred/paused" outcome between done and failed.
- **Fix**: introduce a `deferred` outcome + a "verify the task's declared `writes:`/quit"
  check (the same `writes:` frontmatter already used for artifact inspection). A task whose
  artifact is absent after green gates → `deferred`/`no_result`, NOT `done`. Reconcile
  T021–T030 back to `⏸` referencing B00x before any re-run.

### SEV-4 — Performance: 30 tasks ≈ 3–4 h, no parallelism, no caching

- **Symptom**: engine took ~6 min/task; each gate re-ran the full pytest suite (2.5 min)
  even when a task touched two files.
- **Root cause**: sequential `implement run`; repo-wide gates; no per-task diff scoping; no
  cross-task reuse of venv/test-cache; headless agent cold-start per task.
- **Fix (after correctness is stable)**:
  - Adopt `gate-changed.sh` (diff-scoped gates) — cuts gate time by ~90% on small tasks.
  - Warm-start HTTP-agent sessions (reuse a session/thread, inject only the diff) rather than
    a fresh subprocess per task.
  - `dk.graph waves` already computes safe parallel waves — use them for `implement run
    --parallel N` in the same worktree with per-wave commits (mirror `dk.swarm`'s wave
    model, minus worktrees' venv cost).

### MAJ-5 — Cross-CLI portability & the budget illusion

- **From the docs** (agent runtimes truth table): only `claude` has `--max-budget-usd`;
  **goose has only turn caps**; claude/codex/ex cursor/gemini/qwen opencode differ in
  headless/json/worktree/resume. **goose has no machine-readable stdout at all** — Carbon runs
  goose in production, so the result file is the universal channel.
- **Risk**: a budget written into a goose recipe is a **lie** (Carbon runs on goose). The
  `Capabilities.budget_flag` model + pre-flight ledger + timeout already exist — verify every
  adapter honours its declared capability (`dkify agents conformance`), and **never** write
  agent-specific budget flags into recipes that target goose/codex/cursor.
- **Observed**: the concurrent data-kinetic-carbon-monorepo pipeline shares the SAME goose
  sessions.db, so sessions interleave and are trivially mis-attributed. Add per-repo session
  namespacing or an explicit working-dir guard to prevent cross-repo bleed.

### MAJ-6 — External gate coordination: #1705 open, D-MT-01 merged (partial unblock)

- **dkify side**: G2 = per-org tenancy at `otlp.datakinetic.com`; recorded acceptance → D013 →
  flip commit (T021–T024).
- **dk-alchemy side (VERIFIED today)**:
  - **#1705 is still OPEN**, all three acceptance boxes unchecked → G2 *not* satisfied today.
  - **But D-MT-01 (PR #1706, on main)** re-scoped it: **traces are tenant-isolatable NOW via
    a `local_tempo` passthrough + `org` on spans — zero platform change**; metrics/logs
    deferred behind Alloy config validation; backend multi-tenancy tracked.
  - **Newer** `feat(054)` work (cluster telemetry dimension + registry tenancy schema,
    #1733/#1734/#1735) added `otelcol.processor.attributes.cluster` for ALL three signals and
    a CI job validating Alloy config (#1735) — **the previously-missing "River validation in
    CI" prerequisite is now landing**.
- **Net for dkify**: the trace half of G2 is effectively unblocked (matches dkify plan's own
  R2/D-MT-01 reconciliation — "trace path needs less than a full tenancy partition"). dkify's
  `FR-005` gate still names the *flip* on per-org-credential safety, which remains gated.
- **Action**: track #1705 actively; the D-MT-01 (dk-alchemy) naming collides with D-MT-01
  (dkify research) — rename one to avoid cross-repo confusion; re-evaluate whether the default
  flip can land against the *trace-only* tenancy once #1705's acceptance or D-MT-01's trace
  path satisfies FR-005's safety bar.

---

## 2. Consolidated recommendation set (P0 → P3)

### P0 — correct & safe (do first)
1. **Make rollback non-destructive to pipeline state**:
   - Commit planning artifacts at phase boundaries in `dk.auto`.
   - `rollback_to` refuses/restricts when the tree has untracked non-task state; scope a
     rollback to `run.files_touched`, never blanket `git clean -fd`.
2. **Land `fix/scaffold-gates-and-runtime`** and adopt `gate-changed.sh` (diff-scoped
   ruff/mypy + `DK_VENV`); reconcile my `e3c6512` onto it. Keeps verification honest AND fast.
3. **Add a `deferred` outcome + declared-artifact check** in `implement_task`; re-tick
   T021–T030 to `⏸`/blocked referencing B002–B011. Do not re-run 002 until P0 is in.

### P1 — correct & portable
4. **Conformance is load-bearing**: `dkify agents conformance` MUST fail CI if any adapter
   misdeclares (esp. `budget_flag`). Enforce pre-flight budget + timeout as the *only*
   universal cap; strip agent-specific budget args from cross-agent recipes. (goose/Carbon
   correctness.)
5. **Session isolation per repo** (working-dir guard / namespaced session ids) so concurrent
   pipelines can't cross-read.
6. **Result-channel honesty** for goose/Carbon: keep the result file the universal channel;
   make "sentinel line missing + no result file + rc 0" surface as `no_result` (already the
   model — wire it into wave tables so a no-op is never ✓).

### P2 — performance
7. `implement run --parallel` using `dk.graph waves`, default `--keep-going`, per-wave commits.
8. Warm-start agent sessions (one long-lived headless session, per-task diff injection);
   reuse `.pytest_cache`; diff-scoped gates.
9. Cache resolved gates/model aliases (`.dk/cache/*`) to avoid re-reading
   `models.yaml`/prices per task.

### P3 — coordination & docs
10. Track #1705 with a polled job; on D-MT-01 (dk-alchemy) trace-path landing, re-open the
    FR-005 decision (can the flip ship against trace-only tenancy?).
11. Cross-repo decision-name hygiene (dk-alchemy `D-MT-01` ↔ dkify `D-MT-01`).
12. Record this incident in `lessons.md` (rollback-deletes-untracked) — this is the B‑class
    pattern recurring; it needs a permanent guard, not a lesson.

---

## 3. Sequence / work plan

| # | Work item | Effort | Depends | Exit signal / status (2026-09-07) |
|---|---|---|---|---|
| 1 | P0-1: phase-boundary artifact commit + rollback guard | M | — | **SHIPPED** 67bf5d1 — `rollback_scoped` + keep-set + dk.auto checkpoint; regression test; suite 1567 green |
| 2 | P0-2: merge `fix/scaffold-gates-and-runtime`; reconcile gates | S | 1 | **DONE** (PR#31 already merged; PR#46 carries the reconcile: gates resolve venv, dkify gates = pytest w/ DK_VENV) |
| 3 | P0-3: `deferred` outcome + `writes:` artifact check; re-tick 002 | M | 2 | **SHIPPED** 3929bdb — blocked→deferred, no tick/commit; regression test. Re-tick T021-T030: feature#a3b96ac |
| 4 | P1-4: conformance-in-CI + budget-cap audit | M | 2 | **SHIPPED** 87d4b45 — `dkify agents conformance` in CI; budget audit: only claude gets -flag |
| 5 | P1-5/6: session isolation + no-op≠✓ wave guard | M | — | **SHIPPED** b1e18e3 — goose session names carry repo; no-op wave guard already in swarm (verified) |
| 6 | P2-7/8/9: parallel waves, warm sessions, caches | L | 1,3 | **DESIGN DECISION** — same-tree parallel implement is a git race (git add -N + commit are not thread-safe); the provided parallel path is swarm (worktrees, waves, gates from #2). Diff-scoped gates (#2) already cut the dominant per-task cost. Warm-start session reuse tracked as follow-up. |
| 7 | P3-10..12: gate tracking job + naming + lessons | S | — | **IN PROGRESS** — #1705 polled via #1737/#78; lessons entry next |

Effort: S≈<1d, M≈1–2d, L≈3–5d, each behind its own gate.

---

## 4. Recommended #1 single decision
**Land the rollback-safety fix FIRST and make it the regression test for everything else.**
The other defects degrade correctness/performance; this one **erases work**. Everything else
in P0 is cheap once the artifact-commit + rollback guard exist, because the ledger/tree
reconciliation (P0-3) depends on artifacts surviving. Until then: do not run
`dkify implement run` on an uncommitted-untracked tree.

---

## 5. Open questions for the user (clarifying)

## 5a. Decisions recorded 2026-09-07 (user's answers)

1. **Scope = stabilize dkify first.** Across all seven runtimes, dkify's own engine, not the
   concurrent carbon pipeline.
2. **Gates = scaffold design.** Land `fix/scaffold-gates-and-runtime` (PR #31, already merged
   to main) and rebase my venv fix onto it. Done: `fix/stabilize-gates-runtime-budget`
   branch, commit `0e83e03`. dkify's own `.dk/gates.yaml` keeps pytest as the honest gate
   (CI enforces pytest only; ruff/mypy are pre-existing in this tree) but spells it through
   `${DK_VENV:-.dk/.venv}` and ships `gate-changed.sh` for diff-scoped tools.
3. **Budget = usage warnings only, no hard caps.** Converted SPEND `check_spend` from
   `raise BudgetExceeded` to warn-to-stderr; `BudgetExceeded` retained only for MDLFL
   (model-tier routing correctness, decided at config-load). Claude's native `--max-budget-usd`
   retained (the one agent that genuinely honors it).
4. **T021–T030 → deferred.** Re-ticked `[x]` → `⏸ (deferred — G2 dk-alchemy#1705 open,
   B002–B011; work absent)`, committed on the feature branch. Un-merged while G2 is open
   (FR-011).
5. **Session isolation**: deferred for now (P1 follow-up).
6. **The dk-alchemy unblock source is `.dk/specs/054-tenancy-tiers`, 5 in scope** — the wave
   reconciling the HC-3 live/git label gap (5 namespaces live but undecaled: agent-mesh-prod,
   agent-mesh-staging, dk-data-prod, dk-data-staging, dk-mercury-staging) plus the tenancy
   tiers work (registry `tenancy_tier` schema, Wave A/B/C) that G2 (dk-alchemy#1705) sits on.
   See §7.

## 6. dk-alchemy 054-tenancy-tiers — the G2 unblock source (5 in scope)

Verified from `/Users/nick/Code/dk-alchemy/.dk/specs/054-tenancy-tiers/`:

- **Spec**: three-rung ladder (`shared`/`isolated`/`dedicated`, latter deferred); `P0 unblock`
  (P1 prio) must land first, then P1 name-tiers, P2 enforce-`isolated`. Hard constraints
  HC-1..HC-4; the critical ones for coordination:
  - **HC-3**: live carries the `tenant-default-deny` label on **10** namespaces, git declares
    **5** — the gap is the reconciliation exactly. The "5 in scope" are the five
    live-but-undecaled: `agent-mesh-prod`, `agent-mesh-staging`, `dk-data-prod`,
    `dk-data-staging`, `dk-mercury-staging` (task T013 adds the five lines to namespaces.yaml).
  - **HC-4 / silent-drop trap**: registry.py `_coerce_entry()` `.get()` drops unknown keys
    silently — a `tenancy_tier:` value without a schema change passes CI and does nothing.
    Schema is a prerequisite (T005–T012).
- **Relevance to dkify#42**: dk-alchemy's `D-MT-01` (PR #1706, merged) already re-scoped the
  trace half of G2 — traces tenant-isolate now via `local_tempo` + `org` on spans, zero
  platform change. #1705 remains OPEN (all 3 acceptance boxes unchecked). The 054 registry
  tenancy-tier + enable-`isolated` work is the platform's path to the "per-org (or
  per-credential) tenancy" that FR-005's flip needs.

## 7. Sources / evidence on file
- Incident + recovery: this session (feature 002, T001 gate-127 rollback) — `git log e3c6512`,
  recovery commit c3c4aa2.
- `memory/blockers.md` B002–B011, `memory/lessons.md` (2026-09-05/06 B-class).
- `.dk/plans/2026-09-06-open-issues.md` (issue #38/#37/#33 lineage).
- origin `fix/scaffold-gates-and-runtime` (68af09a) — gate-changed.sh + DK_VENV + setup-runtime.
- dk-alchemy: `gh issue view 1705` (OPEN), PR #1706 D-MT-01 (on main), #1733/#1734/#1735
  (registry tenancy schema, consumer guide, Alloy-config CI validation), branch
  `feat/054-cluster-telemetry-label` (top of tree).