# Agent Kickoff Prompt — Track A: `dkify v3.9.0` (`005-v39-prelaunch-consolidation`)

**Repository:** `/Users/nick/Code/dkify-v3`  
**Feature:** `005-v39-prelaunch-consolidation`  
**Master Coordination Issue:** [data-kinetic/dkify#738](https://github.com/data-kinetic/dkify/issues/738)  
**Paired Counterpart:** `/Users/nick/Code/dk-os` — Feature `018-prelaunch-telemetry-and-constitution`

---

## 1. Mission & Shared Starting State

You are the **Track A (`dkify-v3`) Lead Agent** executing the coordinated pre-prelaunch consolidation for `dkify v3.9.0`, paired with the **Track B (`dk-os`) Lead Agent** working in `/Users/nick/Code/dk-os` on Feature `018-prelaunch-telemetry-and-constitution`.

Both agents start from the exact same ground truth:
1. **Master Coordination Issue:** [data-kinetic/dkify#738](https://github.com/data-kinetic/dkify/issues/738)
2. **Shared Intent & Architecture Briefs (in `/Users/nick/Code/dkify-v3`):**
   - `/Users/nick/Code/dkify-v3/intent.md` — Complete 7-day run feedback audit (`#704`–`#737`, `#615`), legacy purge plan, Status UI design, Consolidated Tag Dictionary, and Validated Local Self-Heal (`dkify heal`).
   - `/Users/nick/Code/dkify-v3/constitution.md` — Central 3-tier evolving `constitution.md` (`dk.constitution.v1`) with `C-01`..`C-10` principles, `0–100` Impact Scores, and Tag Dictionary bindings.
   - `/Users/nick/Code/dkify-v3/dkos-intent-sync.md` — Shared contract and API handoff specification between `dkify v3.9.0`, `python/dkify-ops`, and `dk-os` (`018`).
   - `/Users/nick/Code/dkify-v3/.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-preview.html` — Exact HTML/CSS reference for the upgraded dark engineer Status UI (`src/dkify/share/templates/dashboard.html`).
3. **Scaffolded Feature Directory:** `.dk/specs/005-v39-prelaunch-consolidation/` (`spec.md`, `plan.md`, `tasks.md` — already verified clean by `dkify graph check`: `17 rows, 11 waves, 0 errors, 0 warnings`).

---

## 2. Step-by-Step Pipeline Instructions (`/dk-auto` → `/dk-stage` → `/dk-build`)

### Step 1: Run `/dk-auto` to Complete Clarifications, Cross-Artifact Analysis & Checkpoint
Start immediately by running `/dk-auto` on `005-v39-prelaunch-consolidation`:
1. Read `.dk/specs/005-v39-prelaunch-consolidation/spec.md`, `plan.md`, and `tasks.md`, plus `intent.md` and `constitution.md`.
2. Run `/dk-clarify --auto` on `005-v39-prelaunch-consolidation`, recording any assumptions under `## Clarifications` in `spec.md` with `(source: assumption)` or `(source: brief)`.
3. Run `uv run dkify --json graph check --feature 005-v39-prelaunch-consolidation` (must exit `0`).
4. Run `/dk-analyze --fix` on `005-v39-prelaunch-consolidation` until `analysis.json` has `0` critical and `0` high findings, and write `.dk/specs/005-v39-prelaunch-consolidation/memory/auto.json` with all 6 phases marked `"done"`.

### Step 2: Initialize Stages (`/dk-stage init`) & Drive Implementation (`/dk-build`)
Group `tasks.md` into the 4 stages defined in `plan.md` and execute each stage with `dkify task begin` / `dkify task verify`:

- **Stage 1 (`T001`–`T003`) — Merge `674-memory-hygiene` & Aggressive Legacy Purge:**
  - **T001:** Merge `origin/674-memory-hygiene` (`421f731`) bringing `tags.py:catalog()`, `max_lines`, `unique`, `paths_exist`, `dkify tag check --root`, and `[tags.MEMHY]`.
  - **T002:** Move `src/dkify/adopt.py` (`522` lines) and `src/dkify/share/data/legacy-renders.json` (`115` lines) to `scripts/archive/adopt_3x.py` outside `src/dkify/` (`-522` `CORE_LINES`). Remove `MANIFEST_3X` filename-only blocking in `scaffold.py` and `doctor.py` so an app-owned `.dk/manifest.json` (`#733`) is never mistaken for a `3.0` install. Strip pre-`#546` `.dk/runs/jev.jsonl` and top-level `attempt["jev"]` shims in `report.py` and `doctor.py`.
  - **T003:** Add `dkify clean --legacy` (and invoke during `dkify setup`) to remove dead `3.0` directories (`mesh-cache`, `mesh-queue`, `namespace.yaml*`, `services`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log`, `credentials.json`) from `DKIFY_HOME` (test in a temp `DKIFY_HOME`, never touching real `~/.dk` during pytest).

- **Stage 2 (`T004`–`T009`) — Resolve All 25 Open 7-Day Run Feedback Incidents (`#713`–`#737`) + Multi-Branch Collisions (`#704`–`#706`, `#708`):**
  - **T004 (`#731`, `#721`, `#722`):** In `scaffold._sync(check=True)`, return `1` when `changed > 0 or refused`. In `check.leg_harness`, fail when any nested item in `harness.verify` has `status == "FAIL"`.
  - **T005 (`#734`, `#730`, `#727`, `#720`):** Set default `workers = 1` on serial presets (`lint`, `typecheck`, `docs`) and `workers = min(4, budget)` on parallel test presets; add FIFO waiter ticket ordering and `DK_GATE_SLOT_PID` nested-verify re-entrancy in `budget.py`; change `node` preset to `pnpm run --if-present lint` in `gates.py`; drain/close child pipes promptly on session leader exit in `proc.py`.
  - **T006 (`#715`, `#716`, `#723`, `#735`, `#736`):** Add `runlog.read_jsonl_tail(path, max_bytes=65536)` so `hook stop` and `hook plan-gate` finish in `<80ms` on large logs. In `nudge.py`, ignore stashes where `swarm.json` has `stash_restored == true` (or absent from `git stash list`) and exclude `kind == "hook_slow"` incident events from agent nudges.
  - **T007 (`#729`, `#714`, `#728`, `#726`):** Exclude `.dk/plugins/` from `taskrun.py` dirty walks; pass `changed_files` delta vs `snapshot.json` in `dk.gate-plugin.v1` stdin so `jev` judges only task changes; pass `-f` to `git rm --cached -f --ignore-unmatch` on rollback.
  - **T008 (`#718`, `#719`, `#717`, `#713`, `#724`, `#737`, `#725`, `#732`):** Skip nested `.git/` scratch dirs in `swarm.py:mirror`; add `--stage` to `dkify graph waves`; preserve/resolve full PR URLs in `stage close --pr`; support backticked paths with spaces in `tasks.py`; hydrate locked plugins on cold cache during `dkify sync`.
  - **T009 (`#704`, `#705`, `#706`, `#708`):** Scan `.dk/specs/NNN-*` across all remote refs in `features.taken_numbers()`; add `dkify feature rename <old> <new>`; support `D-YYYYMMDD-slug` / `L-YYYYMMDD-slug` memory IDs; require full gates on the merged head after merging the default branch into a feature branch.

- **Stage 3 (`T010`–`T013`) — Consolidated Tag Dictionary, 3-Tier `constitution.md`, Native `run_usage` (`#615`) & Live Status UI:**
  - **T010:** Expand `src/dkify/share/data/tags.toml` with the 8 canonical tags (`MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT`) + bundled `control/` and `violation/` fixture suites under `src/dkify/share/data/tag-tests/` and `dkify tag check --self-test`.
  - **T011:** Add `src/dkify/constitution.py` and `src/dkify/share/templates/constitution.md` (seeded from `/Users/nick/Code/dkify-v3/constitution.md`), installing `~/.dk/constitution.md` on `dkify setup` and implementing `dkify constitution show [--scores]`, `recommend`, and `apply <ID>`.
  - **T012 (`#615`):** Move `scripts/run_usage` transcript accounting and `dk.run.v3` projection into `src/dkify/usage.py` invoked automatically on `task verify` completion.
  - **T013:** Upgrade `report.py:build_dashboard_data()` and `src/dkify/share/templates/dashboard.html` to match `.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-preview.html`.

- **Stage 4 (`T014`–`T017`) — Mechanical Trace (`#709`), Grounding Notes (`#710`), Product Model (`#711`) & Validated Local Self-Heal (`dkify heal`):**
  - **T014 (`#709`):** Add `dkify check --trace [--feature <name>]`.
  - **T015 (`#710`, `#711`):** Add `.dk/ground/<area>.md` (`dkify ground status`) and `.dk/model/` (`dkify model render|show|init` + cross-branch contradiction check in `dkify check`).
  - **T016:** Add `src/dkify/heal.py` (`dkify heal`) running repairs inside an isolated git worktree (`.dk/runs/<run_id>/heal-wt`), validating with full `dkify task verify`, and applying locally + emitting `dk.heal.patch.v1` only when green.
  - **T017:** Mark all 25 feedback incidents (`#713`–`#737`) fixed via `dkify feedback fix --sha <sha>`, update `capabilities.toml`, and verify `CORE_LINES <= 10500` and hook latency `< 80ms`.

---

## 3. Cross-Agent Coordination Protocol (`data-kinetic/dkify#738`)

Use GitHub Issue **[data-kinetic/dkify#738](https://github.com/data-kinetic/dkify/issues/738)** as the live coordination bus between Track A (`dkify-v3`) and Track B (`dk-os`):

1. **Contract & Schema Lock (After Stage 1 / Stage 3 T010–T012):**
   Post a structured comment on `data-kinetic/dkify#738` (`gh issue comment 738 --repo data-kinetic/dkify --body "..."`) confirming the exact JSON shapes produced by `dkify` for:
   - `dk.run.v3` (`usage.py` output)
   - `dk.constitution.v1` (`~/.dk/ops/constitution.json` / `constitution.py`)
   - `dk.tag-dictionary.v1` (`src/dkify/share/data/tags.toml` + `tag-tests/`)
   - `dk.heal.patch.v1` (`heal.py` output)
   - `dk.benchmarks.v1` (`~/.dk/ops/benchmarks.json` read by `report.py:build_dashboard_data()`)
2. **End-to-End Integration Check Against Local `dk-os` Docker Stack (After Stage 4):**
   Poll `gh issue view 738 --repo data-kinetic/dkify --comments` for the Track B (`dk-os`) agent's `"DK-OS LOCAL DOCKER READY"` comment (`http://localhost:8080` API, `http://localhost:8081` MCP). Once live, run the cross-repo pre-prelaunch smoke test:
   - Register community email against `POST http://localhost:8080/v1/community/register`
   - Sync `dk.run.v3` and fetch `GET http://localhost:8080/v1/benchmarks/baseline` → verify `dkify dashboard` renders live baseline comparison bars
   - Fetch `GET http://localhost:8080/v1/constitution` and `GET http://localhost:8080/v1/tags/dictionary` → verify `dkify constitution show --scores` and `dkify tag check --self-test`
   - Run `dkify heal` on a planted violation and upload `dk.heal.patch.v1` to `POST http://localhost:8080/v1/heals`
   - Post the final E2E verification receipt to `data-kinetic/dkify#738`.
