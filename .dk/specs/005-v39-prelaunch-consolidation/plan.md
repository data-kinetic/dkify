# Implementation plan: `005-v39-prelaunch-consolidation`

**Feature**: `005-v39-prelaunch-consolidation`   **Coordination Issue**: [data-kinetic/dkify#738](https://github.com/data-kinetic/dkify/issues/738)

## Technical Context & Line-Budget Strategy

- **Runtime:** Python ≥ 3.12 (stdlib only at module top-level; lazy PyYAML only for plugin/harness YAML).
- **`CORE_LINES` budget (non-blank lines under `src/dkify/**/*.py`, held by `tests/acceptance/test_budgets.py`):**
  - Measured on `main` (`f6212585`): `13,399 / 13,500`. The brief's `10,127 / 10,500` was stale.
  - Owner rulings 2026-10-18: raise to 15,750 in T001, then **15,000** in T021 (dated comment in `test_budgets.py`); build everything in core; 4.0 brings it back down (#740).
  - Ledger: `674` merge ≈ +105; `adopt.py` out ≈ −450; Jev shims and `MANIFEST_3X` checks ≈ −40; Stage 2 fixes ≈ +450; `#615` usage ≈ +1,200 (core version drops the CLI wrapper and shares `report`/`runlog` helpers); constitution ≈ +200; trace ≈ +120; ground/model ≈ +250; heal ≈ +250; dashboard data ≈ +120 → ≈ 15,600 as estimated, so ≈ 600 lines must be trimmed: the #615 port shares `report`/`runlog` helpers and drops the CLI wrapper, and every task reports its delta. Anything over budget is cut back, not raised again. Measured after T012 (2026-10-18): 14,239 (#615 port +893 net, floor ≈ 830 without dropping tested behaviour); the remaining shares are T011 150, T013 110, T014 90, T015 160, T016 180, T020 70 (≈ 760 of 761).
- **DK-OS seam:** dkify never speaks HTTP to DK-OS. It reads `config.ops_dir(project)` (`<connection root>/.dk/runs/ops/`: `benchmarks.json` at launch; `constitution.json`, `heal-recipes.json` optional) and writes files dkify-ops uploads. Every reader degrades to local data when a file is absent. dkify authors the contracts it produces (telemetry digest, `dk.incident.v1`, `dk.heal.patch.v1`) in `schemas/` with golden vectors (FR-031), and posts the sha on dkify#738.
- **Startup & Hook Budget:** `dkify --version` `< 60ms`; all hooks (`pre-tool`, `post-tool`, `brief`, `stop`) `< 80ms` by using bounded tail-seek (`64 KB`) on `.dk/runs/*.jsonl`.

---

## Stage Architecture

### Stage 1 — Aggressive Legacy Purge & `674-memory-hygiene` Merge (`FR-001`–`FR-004`, `FR-021`)
1. Merge `origin/674-memory-hygiene` (`421f731`) bringing `tags.py:catalog()`, `max_lines`, `unique`, `paths_exist`, and `dkify tag check --root`.
2. Move `src/dkify/adopt.py` and `src/dkify/share/data/legacy-renders.json` to `scripts/archive/`, remove `adopt` from `cli.COMMAND_MODULES` (or replace with a 10-line pointer to `scripts/archive/adopt_3x.py`), and remove `MANIFEST_3X` filename-only blocking in `scaffold.py` and `doctor.py` (fixing `#733`).
3. Strip legacy `.dk/runs/jev.jsonl` and top-level `attempt["jev"]` fallbacks in `report.py` and `doctor.py`.
4. Add `dkify clean --legacy` (and invoke during `dkify setup`) to purge `3.0` directories (`mesh-cache`, `mesh-queue`, `namespace.yaml*`, `services`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log`, `credentials.json`) from `DKIFY_HOME`.

### Stage 2 — 7-Day Run Feedback Backlog Fixes (`#713`–`#737`, `#704`–`#706`, `#708`) (`FR-005`–`FR-020`)
1. **Fail-Closed `check` (`scaffold.py`, `check.py`):**
   - `scaffold._sync(check=True)` returns `1` when `changed > 0 or refused` (`#731`).
   - `check.leg_harness` fails when any nested check in `harness.verify` has `status == "FAIL"` (`#721`, `#722`).
2. **Gate Budget & Subprocess Draining (`budget.py`, `gates.py`, `proc.py`):**
   - Set `workers = 1` on serial presets (`lint`, `typecheck`, `docs`) and `workers = min(4, budget)` on parallel test presets; add FIFO waiter ordering in `budget.py` (`#734`).
   - Export `DK_GATE_SLOT_PID` when holding a budget grant so descendant `dkify task verify` calls reuse the parent grant instead of deadlocking (`#730`).
   - Fix `node` lint preset to `pnpm run --if-present lint` (`#727`) and close/drain leaked child pipes when the session leader exits in `proc.run()` (`#720`).
3. **Sub-80ms Hooks & Truthful Nudges (`hooks.py`, `nudge.py`, `runlog.py`):**
   - Add `runlog.read_jsonl_tail(path, max_bytes=65536)` used by `hook stop`, `hook plan-gate`, and `nudge.py` (`#715`, `#716`).
   - Filter out stashes where `swarm.json` records `stash_restored == true` (or absent from `git stash list`) and filter out `kind == "hook_slow"` incident events in `nudge.py` (`#723`, `#735`, `#736`).
4. **Task Delta Isolation, Rollback & Swarm/Stage/Graph Fixes (`taskrun.py`, `swarm.py`, `stage.py`, `graph.py`, `tasks.py`, `plugins.py`, `features.py`):**
   - Exclude `.dk/plugins/` from `taskrun.py` dirty walks (`#729`), pass `changed_files` delta vs `snapshot.json` to `dk.gate-plugin.v1` stdin (`#714`, `#728`), and pass `-f` to `git rm --cached -f --ignore-unmatch` on rollback (`#726`).
   - Skip nested `.git/` / scratch dirs in `swarm.py:mirror` (`#718`, `#719`), add `--stage` to `dkify graph waves` (`#717`), preserve/resolve full PR URLs in `stage close --pr` (`#713`, `#724`), support spaces in backticked `tasks.md` file paths (`#737`), and hydrate locked plugins on cold cache during `dkify sync` (`#725`, `#732`).
   - Scan `.dk/specs/NNN-*` across all remote refs in `features.taken_numbers()` (`#704`), add `dkify feature rename <old> <new>` (`#705`), support collision-free `D-YYYYMMDD-slug` / `L-YYYYMMDD-slug` IDs (`#706`), and require full gates after merging default branch into a feature branch (`#708`).

### Stage 3 — 3-Tier `constitution.md`, Consolidated Tag Dictionary, Native `run_usage` & Status UI (`FR-021`–`FR-026`)
1. **Consolidated Tag Dictionary (`src/dkify/share/data/tags.toml` + `src/dkify/share/data/tag-tests/`):**
   - Populate `tags.toml` with `MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT` and ship `control/` + `violation/` fixture suites verified by `dkify tag check --self-test`.
2. **3-Tier `constitution.md` (`src/dkify/constitution.py`, `src/dkify/share/templates/constitution.md`):**
   - Install `constitution.md` to `~/.dk/constitution.md` during `dkify setup` and sync to `.dk/memory/constitution.md`.
   - Implement `dkify constitution show [--scores]`, `recommend`, and `apply <ID>` computing Impact Scores (`0–100`) from `.dk/runs/`, or `ops_dir/constitution.json` when present.
3. **Native `run_usage` (`#615`) & Upgraded Status UI (`src/dkify/usage.py`, `src/dkify/report.py`, `src/dkify/share/templates/dashboard.html`):**
   - Move `scripts/run_usage` transcript accounting and `dk.run.v3` projection into `src/dkify/usage.py` invoked automatically on `task verify` / `session-end`.
   - Publish `schemas/dk.telemetry-digest.v1.json`, `schemas/dk.incident.v1.json`, `schemas/dk.heal.patch.v1.json` (+ `schemas/contracts/*.md`, golden vectors under `tests/fixtures/`) built by dkify's projection code (FR-031).
   - Upgrade `report.py:build_dashboard_data()` and `share/templates/dashboard.html` to the dark engineer Status UI cockpit with model benchmarks vs. baseline, active stage/wave progress, assumptions, heal badges, and tag/constitution health.

### Stage 4 — Mechanical Trace (`#709`), Grounding Notes (`#710`), Product Model (`#711`) & Validated Local Self-Heal (`dkify heal`) (`FR-027`–`FR-030`)
1. **`dkify check --trace` (`src/dkify/check.py`):** Scan `spec.md` for `**FR-NNN**` / `**SC-NNN**`, expand range citations in test files, verify `[DOC: <path>]` and `[MANUAL: <evidence>]`, and report uncovered IDs.
2. **Grounding Notes & Product Model (`src/dkify/ground.py`):**
   - `.dk/ground/<area>.md` commit-anchored fact parser and `dkify ground status` (`git diff --quiet <sha> HEAD -- <paths>`).
   - `.dk/model/` node renderer (`dkify model render|show|init`) and `dkify check` invariant enforcement across open branches.
3. **Validated Local Self-Heal (`src/dkify/heal.py`):**
   - `dkify heal` runs deterministic/recipe repairs inside an isolated worktree (`.dk/runs/<run_id>/heal-wt`), executes full `dkify task verify`, and applies the commit + emits `dk.heal.patch.v1` only when all gates pass.
