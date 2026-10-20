# Feature specification: `dkify v3.9.0` Pre-Prelaunch Consolidation — Legacy Purge, 7-Day Backlog Resolution, Central Constitution, Tag Dictionary, Status UI, Traceability, Grounding & Product Model

**Feature**: `005-v39-prelaunch-consolidation`   **Branch**: `738-v39-prelaunch-consolidation`   **Created**: 2026-10-18  
**Coordination Issue**: [data-kinetic/dkify#738](https://github.com/data-kinetic/dkify/issues/738) (paired with `data-kinetic/dk-os` Feature `018-prelaunch-telemetry-and-constitution`)  
**Input**: `intent.md`, `constitution.md`, `dkos-intent-sync.md`, `origin/674-memory-hygiene`, and the complete 7-day run feedback backlog (`#704`–`#737`, `#615`).

---

## User scenarios

### US1 — Aggressive Legacy Purge & Clean `v3.9` Machine/Repo State (P1; Stage 1)

An operator or developer upgrading to `dkify v3.9.0` carries zero `2.x` (`dk.*` skills), `3.0` (`.dk/manifest.json`, `.dk/config.yaml`, `.dk/dkify.sqlite`, `mesh-cache`, `namespace.yaml`), or `3.6` (in-core `jev.jsonl`) compatibility debt, and an application that owns its own `.dk/manifest.json` (`#733`) is never mistaken for a legacy `3.0` install.

**Independent test**: Running `dkify check`, `dkify doctor`, and `dkify sync` in a repo containing an app-owned `.dk/manifest.json` passes with zero legacy warnings; `dkify clean --legacy` removes dead `3.0` directories from `DKIFY_HOME` without touching `.dk/runs/`, `feedback/`, or `share/`.

**Acceptance scenarios**:
1. **Given** a project with an application-owned `.dk/manifest.json` lacking `3.0` manifest keys (`#733`), **When** `dkify sync` or `dkify doctor` runs, **Then** it treats `.dk/manifest.json` as an ordinary repo file and never blocks `sync` (`FR-001`, `FR-002`).
2. **Given** `src/dkify/` core modules, **When** `CORE_LINES` is measured, **Then** `adopt.py` (`522` lines) and `share/data/legacy-renders.json` (`115` lines) are moved to `scripts/archive/adopt_3x.py` outside `src/dkify/` and pre-`#546` `.dk/runs/jev.jsonl` shims are removed (`FR-001`, `FR-003`).
3. **Given** a `DKIFY_HOME` containing legacy `3.0` remnants (`mesh-cache/`, `mesh-queue/`, `namespace.yaml*`, `services/`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log`, `credentials.json`), **When** `dkify clean --legacy` (or `dkify setup`) runs, **Then** all legacy `3.0` entries are removed while `bin/`, `share/`, `feedback/`, `plugins/`, and `constitution.md` remain intact (`FR-004`).

---

### US2 — Fail-Closed Verification, Fair Gate Budgets, Sub-80ms Hooks & Truthful Nudges (P1; Stage 2)

Every incident reported from `v3.7`–`v3.8.1` runs (`#713`–`#737`, `#704`–`#706`, `#708`) is resolved with a regression test.

**Independent test**: Each of the 25 incident fingerprints (`#713`–`#737`) and multi-branch collision cases (`#704`–`#706`, `#708`) has a dedicated unit/acceptance test reproducing the failure and proving the fix.

**Acceptance scenarios**:
1. **Given** a hand-edited `dkify`-owned skill file (`.agents/skills/dk-plan/SKILL.md`), **When** `dkify sync --check` or `dkify check` runs (`#731`), **Then** it exits `1` naming the refused file (`FR-005`).
2. **Given** a harness whose native CLI probe returns `status == "FAIL"`, **When** `dkify check` runs (`#721`, `#722`), **Then** `check.leg_harness` fails with exit `1`, matching standalone `dkify harness verify` (`FR-006`).
3. **Given** an outer `pytest` gate holding machine budget slots that spawns a nested `dkify task verify` (`#730`), or a 1-worker docs gate competing with a multi-worker `pytest` gate (`#734`), **When** `budget.acquire()` runs, **Then** nested descendants inherit `DK_GATE_SLOT_PID` without deadlocking and serial presets default to `workers = 1` with FIFO ticket fairness (`FR-007`, `FR-008`).
4. **Given** a large `.dk/runs/events.jsonl` (`>5 MB`), **When** `hook stop` or `hook plan-gate` runs (`#715`, `#716`, `#723`, `#735`, `#736`), **Then** it reads only the tail (`≤64 KB`), completes in `<80ms`, ignores `stash_restored == true` stashes, and never nudges the agent on `hook_slow` telemetry (`FR-009`, `FR-010`).
5. **Given** pre-existing dirty files (`.cursor/`, `.archify/`) or `.dk/plugins/jev/jev.jsonl` written by attempt 1 (`#714`, `#728`, `#729`) or a newly staged file on a red gate (`#726`), **When** `task verify` runs or rolls back, **Then** `.dk/plugins/` logs are excluded from task work, `jev` receives only the captured task delta, and rollback uses `git rm --cached -f` (`FR-011`, `FR-012`).
6. **Given** `swarm merge` with read-only `.git/objects` in scratch dirs (`#718`, `#719`), `dkify graph waves --stage` (`#717`), `dkify stage close --pr 16` (`#713`, `#724`), `node` preset `pnpm run --if-present lint` (`#727`), backticked paths with spaces in `tasks.md` (`#737`), cold-cache locked plugins (`#725`, `#732`), remote branches with non-`NNN` names (`#704`, `#705`), parallel branch `D###`/`L###` entries (`#706`), and merging `main` into a feature branch (`#708`), **Then** each succeeds deterministically (`FR-013`–`FR-020`).

---

### US3 — 3-Tier Evolving `constitution.md`, Consolidated Tag Dictionary, Live Status UI & Native Usage Capture (P1; Stage 3)

Every developer gets a centralized, evolving `constitution.md` (`~/.dk/constitution.md` ↔ `.dk/memory/constitution.md`) with empirical Impact Scores (`0–100`), a pre-tested **Consolidated Tag Dictionary** (`tags.toml` + `control/` & `violation/` fixtures), native `dk.run.v3` usage capture (`#615`), and the upgraded **Live Local Status UI (`dkify dashboard --serve --open`)**.

**Independent test**: `dkify constitution show --scores` prints principles `C-01`..`C-10` with their Impact Scores; `dkify tag check --self-test` runs `dkify tag check --root` on all bundled `control/` and `violation/` fixtures and exits `0`; `dkify dashboard` renders model benchmarks, stage/wave progress, assumptions, heal badges, and tag dictionary health.

**Acceptance scenarios**:
1. **Given** `origin/674-memory-hygiene` merged and expanded with canonical dictionary tags (`MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT`), **When** `dkify tag check --self-test` runs, **Then** every dictionary tag passes its `control/` fixture and fails its `violation/` fixture (`FR-021`, `FR-022`).
2. **Given** packaged `share/templates/constitution.md`, **When** `dkify setup` and `dkify constitution show|recommend|apply` run, **Then** `~/.dk/constitution.md` is installed, impact scores (`0–100`) are computed from `.dk/runs/` + `ops_dir/constitution.json` when present, and `apply <ID>` activates the linked dictionary tag (`FR-023`, `FR-024`).
3. **Given** a completed task attempt in Claude Code, **When** `task verify` finishes (`#615`), **Then** packaged `dkify` captures `task.usage` and projects `dk.run.v3` without requiring a checkout of `dkify-v3`'s `scripts/` directory (`FR-025`).
4. **Given** `dkify dashboard [--serve]`, **When** `build_dashboard_data()` runs, **Then** it emits `versions`, `assumptions`, `lane_benchmarks`, `healed_runs`, `tag_dictionary`, and `constitution_scores` and renders the dark engineer Status UI (`FR-026`).

---

### US4 — Mechanical Requirement Traceability (`#709`), Grounding Notes (`#710`), Product Model (`#711`) & Validated Local Self-Heal (`dkify heal`) (P1; Stage 4)

`dkify check --trace` mechanically traces every `FR-NNN` / `SC-NNN` requirement to test citations; `.dk/ground/<area>.md` caches commit-anchored facts about the codebase; `dkify model` maintains a drift-checked product model; and `dkify heal` validates local self-heal repairs in an isolated git worktree via `dkify task verify` before applying them.

**Acceptance scenarios**:
1. **Given** a spec with `**FR-NNN**` and `**SC-NNN**` IDs (`#709`), **When** `dkify check --trace` runs, **Then** it expands range citations (`FR-001–FR-004`), verifies `[DOC: <path>]` and `[MANUAL: <evidence>]` exemptions, and fails when a requirement lacks a test citation (`FR-027`).
2. **Given** `.dk/ground/<area>.md` citing file paths and a commit SHA (`#710`), **When** a cited file changes between that SHA and `HEAD`, **Then** `dkify ground status` marks that fact stale (`FR-028`).
3. **Given** `.dk/model/` nodes citing code paths and invariants (`#711`), **When** a PR modifies a node's cited code without updating the node, or two open branches cite the same node, **Then** `dkify check` reports the drift or cross-branch contradiction (`FR-029`).
4. **Given** a failed gate or tag check with a known repair recipe, **When** `dkify heal` runs, **Then** it creates an isolated git worktree under `.dk/runs/<run_id>/heal-wt`, applies the fix, runs full `dkify task verify`, and applies the commit + writes `dk.heal.patch.v1` **only** if `task verify` exits `0` (`FR-030`).

---

## Requirements

### Functional requirements

**Stage 1 — legacy purge (US1)**
- **FR-001**: `src/dkify/adopt.py` and `src/dkify/share/data/legacy-renders.json` leave `src/dkify/` (kept for reference at `scripts/archive/adopt_3x.py`, not packaged); `dkify adopt` is no longer a command; their tests go with them.
- **FR-002**: No dkify command (`sync`, `doctor`, `check`) treats a project as a dkify 3.x install because `.dk/manifest.json` exists; an app-owned `.dk/manifest.json` is an ordinary repo file (`#733`).
- **FR-003**: The pre-`#546` in-core Jev readers are gone: nothing reads `.dk/runs/jev.jsonl` or a top-level `attempt["jev"]`; Jev results come only from the jev connector's gate records.
- **FR-004**: `dkify clean --legacy` deletes the dkify 3.0 remnants `mesh-cache/`, `mesh-queue/`, `namespace.yaml*`, `services/`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log` and `credentials.json` from `DKIFY_HOME`, lists them first with `--dry-run`, and touches nothing else; `dkify setup` runs the same purge and reports what it removed.

**Stage 2 — 7-day backlog (US2)**
- **FR-005**: `dkify sync --check` (and so `dkify check`) exits 1 naming each refused dkify-owned file, even when nothing else changed (`#731`).
- **FR-006**: `dkify check`'s harness leg fails whenever `harness.verify` reports any nested check with `status == "FAIL"`, agreeing with `dkify harness verify` (`#721`, `#722`).
- **FR-007**: A gate that does not set `workers` reserves a bounded share of the machine budget — 1 slot for serial presets (lint, typecheck, docs), `min(4, budget)` for test presets — and waiters are granted in FIFO order, so a small gate is not starved by repeated large grants (`#734`).
- **FR-008**: A process started under a held gate grant (`DK_GATE_SLOT_PID` set to the holder) reuses that grant instead of acquiring again, so a nested `dkify task verify` inside a gate cannot deadlock on its parent's slots (`#730`).
- **FR-009**: `hook stop` and `hook plan-gate` read only the tail (≤ 64 KB) of `.dk/runs/*.jsonl` through `runlog.read_jsonl_tail()` and stay under the 80 ms hook budget on a 10 MB `events.jsonl` (`#715`, `#716`).
- **FR-010**: Stop-hook nudges never ask the agent to restore a swarm stash that `swarm.json` marks `stash_restored` or that `git stash list` no longer holds, and never present dkify's own `hook_slow` incident events as something to investigate (`#723`, `#735`, `#736`).
- **FR-011**: `task verify` never counts `.dk/plugins/**` runtime files as task work, and the `dk.gate-plugin.v1` payload carries `changed_files` — the task's delta against its `snapshot.json` — so plugin judges see only the task's own changes (`#729`, `#714`, `#728`).
- **FR-012**: Rolling back a red attempt that staged a new file succeeds (`git rm --cached -f --ignore-unmatch`) and leaves the tree at `pre_sha` (`#726`).
- **FR-013**: `swarm merge` mirrors lane run artifacts without following nested `.git/` directories or failing on read-only files (`#718`, `#719`).
- **FR-014**: `dkify graph waves --stage <N>` limits the waves to the tasks of stage N in `stage-status.md`, as `dk-swarm` documents (`#717`).
- **FR-015**: `dkify stage close --pr <N>` records a full pull-request URL: it keeps an existing URL for the same PR number and builds one from the `origin` GitHub remote for a bare number (`#713`, `#724`).
- **FR-016**: The node gate preset runs `pnpm run --if-present lint` (flag before the script) (`#727`), and `proc.run()` returns promptly once the session leader exits even when a leaked descendant still holds its output pipes (`#720`).
- **FR-017**: `tasks.md` declarations accept backticked paths containing spaces; a token that cannot be a path is reported with its own diagnostic, never a misleading `TASK-ORPHAN` (`#737`).
- **FR-018**: `dkify sync` on a cold `DKIFY_HOME` hydrates every plugin pinned in the lock, or fails closed naming the plugin it could not fetch (`#725`, `#732`).
- **FR-019**: `dkify feature new` never reissues a number used by `.dk/specs/NNN-*` on any local or remote-tracking ref, whatever the branch is called (`#704`); `dkify feature rename <old> <new>` renumbers or renames a feature directory and its references (`#705`).
- **FR-020**: New decisions and lessons take collision-free ids (`D-YYYYMMDD-slug`, `L-YYYYMMDD-slug`) while existing `D###` / `L###` ids stay valid (`#706`); after the default branch is merged into a feature branch, `dkify tasks` and `dkify stage close` report NOT VERIFIED until the full gates pass on that head (`#708`, reusing `#666`).

**Stage 3 — tags, constitution, usage, Status UI (US3)**
- **FR-021**: `origin/674-memory-hygiene` (PR `#712`) is merged: `tags.py:catalog()`, the `max_lines` / `unique` / `paths_exist` check kinds with per-rule `scope`, `dkify tag check --root DIR`, and the packaged `[tags.MEMHY]`.
- **FR-022**: The packaged dictionary (`share/data/tags.toml`) ships `MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT` and `IMMUT`, each with `control/` and `violation/` fixtures under `share/data/tag-tests/<ID>/`; `dkify tag check --self-test` passes when every tag's control exits 0 and its violation exits 1.
- **FR-023**: The constitution resolves in three tiers — packaged `share/templates/constitution.md`, machine `~/.dk/constitution.md` (installed by `dkify setup`, never overwritten once edited), repo `.dk/memory/constitution.md` — principles `C-01`..`C-10`, each bound to a dictionary tag or a named gate.
- **FR-024**: `dkify constitution show [--scores]` prints the principles and their 0–100 Impact Scores (weighted 40/25/20/15 from local `.dk/runs/` records, or the fleet score from `ops_dir/constitution.json` when present); `recommend` ranks principles not yet active; `apply <ID>` adds the principle's dictionary tag to `.dk/config.toml` and runs that tag's self-test.
- **FR-025**: Packaged dkify captures `task.usage` (tokens in five buckets, compactions, `rereads_after`) from the agent transcript when `task verify` finishes, and projects attempts to `dk.run.v3`, with no checkout of this repo's `scripts/` (`#615`); `scripts/run_usage/` is removed.
- **FR-026**: `build_dashboard_data()` adds `versions`, `assumptions`, `lane_benchmarks`, `healed_runs`, `tag_dictionary` and `constitution_scores` (additive only), reading `ops_dir/benchmarks.json` when present and the repo's own history otherwise; `dashboard.html` renders them as the dark Status UI of `status-ui-preview.html`, self-contained with no network.
- **FR-031**: dkify publishes the payload contracts it produces for DK-OS — the anonymized telemetry digest (a `dk.run.v3` subset), `dk.incident.v1` and `dk.heal.patch.v1` — as `schemas/*.json` + `schemas/contracts/*.md` with golden vectors under `tests/fixtures/`, built by dkify's own projection code and pinned by tests. The digest hashes paths and repo names with a local salt (`~/.dk/salt`, created 0600), lists its fields so DK-OS can redact against them, and ships a vector carrying a secret-shaped string and an absolute path that the projection redacts. The JSON output of the three commands dkify-ops pulls — `dkify --json usage export [--since <cursor>]`, `usage digest`, `feedback incidents` — is frozen with one vector each (pull model agreed with Track B on dkify#738: dkify never writes under `ops/`).

**Stage 4 — trace, grounding, model, heal (US4)**
- **FR-027**: `dkify check --trace [--feature <name>]` lists every `FR-NNN` / `SC-NNN` in `spec.md`, finds the tests that cite each (ranges such as `FR-001–FR-004` expand), accepts `[DOC: <path>]` (path must exist) and `[MANUAL: <evidence>]` exemptions, and exits 1 naming each uncovered id (`#709`).
- **FR-028**: `.dk/ground/<area>.md` notes cite files and the commit they were verified at; `dkify ground status` marks a note stale when a cited file changed between that commit and `HEAD` (`#710`).
- **FR-029**: `.dk/model/` nodes cite code paths; `dkify model init|render|show` manage them, and `dkify check` reports a node whose cited code changed without the node, and two open branches that change the same node (`#711`).
- **FR-030**: `dkify heal <run_id>` rebuilds the failed attempt in an isolated worktree under `.dk/runs/<run_id>/heal-wt`, applies a repair (a matching recipe, or a patch the agent supplies with `--patch`), runs the task's full gates there, and only when they pass writes `.dk/runs/<run_id>/heal.json` (`dk.heal.patch.v1`); `--apply` then lands the verified commit on the current branch. A red heal leaves the checkout untouched.

### Success criteria

- **SC-001**: `CORE_LINES` (non-blank lines under `src/dkify/**/*.py`, `tests/acceptance/test_budgets.py`) stays within 15,000 (owner ruling 2026-10-18, superseding the same day's 15,750); bringing it back down is the 4.0 goal, #740.
- **SC-002**: `dkify --version` median < 60 ms; `hook stop` and `hook plan-gate` < 80 ms on a 10 MB `events.jsonl`.
- **SC-003**: All 25 local feedback incidents behind `#713`–`#737` are marked fixed with commit SHAs via `dkify feedback fix`, and `capabilities.toml` lists the new commands. [MANUAL: 2026-10-18, T017 fe8c2c8d — `dkify feedback list` shows all 25 fingerprints behind #713–#737 `fixed` with their merge shas; `tests/test_capabilities.py` holds the eleven new ledger rows]
- **SC-004**: Every incident fixed in Stage 2 has a regression test that fails before its fix and passes after; `uv run pytest` is green at every stage close. [MANUAL: each regression test is named in its task's commit and in capabilities.toml; stage-status.md records each stage's exit gate result (full suite and `dkify check` green, timing suite 46/46)]
- **SC-005**: `dkify tag check --self-test` passes for all 8 dictionary tags, and `dkify check --trace` on this feature reports no uncovered requirement. [MANUAL: `dkify tag check --self-test` → pass (8 tags) and this trace clean at the Stage 4 close, 2026-10-18 (T024)]

## Clarifications

### Session 2026-10-18
- Q: `CORE_LINES` budget — the brief's `10,127 / 10,500` was stale (main is `13,399 / 13,500`, `#615` alone is `1,485` lines)? → A: raise once to 15,750 and build everything in core (source: user) — owner ruling 2026-10-18; SC-001 rewritten; the raise lands in T001 with a dated comment in `test_budgets.py`.
- Q: Is 15,750 the number? → A: no — 15,000 for now, and a 4.0 goal (milestone 4.0.0, #740, proposed ≤ 12,000) to bring it back to an efficient size (source: user, 2026-10-18); T021 sets it, and the build trims (a lean #615 port sharing `report`/`runlog` helpers) rather than raising it again.
- Q: How do the four stages land, given `[build] pr = "none"`, `autoclose = "ask"`? → A: one branch `738-v39-prelaunch-consolidation`, each stage closed locally on green gates + green `dkify check` (autoclose `local` for this run), then pushed with one stacked draft PR per stage for review; never merged by the agent (source: user).
- Q: How destructive is `dkify clean --legacy` / the `setup` purge? → A: delete outright, as briefed; `--dry-run` lists first (source: user). Known cost (analysis A9): dkify 3.0 shares `DKIFY_HOME`, and `credentials.json` / `sessions.jsonl` / `namespace.yaml` are a live 3.0 CLI's state, so a machine still running 3.0 loses it on `setup`.
- Q: Where does dkify read DK-OS data (`benchmarks.json`, `constitution.json`, `heal-recipes.json`)? → A: `config.ops_dir(project)` (`<connection root>/.dk/runs/ops/`), not `~/.dk/ops/`; only `benchmarks.json` exists at launch, the others are optional (source: user via Track B agreement on dkify#738) — repo convention; dkify-ops writes them.
- Q: Does v3.9.0 depend on DK-OS `/v1/heals`, `/v1/run-issues`, `/v1/constitution` or `/v1/tags/*`? → A: no; those are post-launch in dk-os 018. dkify never speaks HTTP to DK-OS; it writes files (`dk.run.v3` export, `heal.json`) that dkify-ops uploads, and degrades gracefully when ops files are absent (source: user, owner decision relayed by Track B 2026-10-18).
- Q: Who owns the cross-repo contracts? → A: dkify authors what it produces (telemetry digest, `dk.incident.v1`, `dk.heal.patch.v1`; FR-031) and posts the commit sha on dkify#738; dk-os authors `dk.benchmarks.v1`, `dk.community.registration.v1` and the `fixed_in` advisory for dkify to pin (source: user via Track B agreement).
- Q: Which eight tags make the dictionary (the intent lists `RBAC` in one place)? → A: `MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT` as in tasks.md; `RBAC` and `SEGMN` later (source: brief).
- Q: Does `dkify heal` run a repair agent? → A: no — dkify reports and verifies, the agent does the work: heal applies a matching recipe (built-in, or `ops_dir/heal-recipes.json` when present) or a patch the agent passes with `--patch`; it validates and records by default and lands the commit only with `--apply`, as the intent's `dkify heal [<run_id>] [--apply]` shows (source: assumption) — reversible, keeps the checkout untouched unless asked.
- Q: What replaces `dkify adopt`? → A: nothing in the CLI; the code is kept at `scripts/archive/adopt_3x.py` for reference, and a 3.x tree gets no special handling (source: brief) — dk-os confirmed it pins its own dkify (3.0.0rc3 for E2B v2) and imports nothing from main.
- Q: `#706` id shape — one file per decision, or date-slug ids? → A: date-slug ids (`D-YYYYMMDD-slug`, `L-YYYYMMDD-slug`) appended to the existing files, every reader accepting both shapes, and `merge=union` for `decisions.md` / `lessons.md` written into `.gitattributes` by `dkify init`/`sync`; one-file-per-decision is a follow-up issue (source: assumption) — smallest change that removes both the renumbering and the append conflict.
- Q: `#708` mechanism? → A: reuse the `#666` full-gates record: when HEAD's history gains a merge of the default branch after the last green full-gates record, `dkify tasks` and `stage close` say NOT VERIFIED until a full gates run on that head is green (source: brief — issue `#708` Ask).
- Q: Can usage capture fail a task? → A: no; capture after `task verify` is best effort, records `usage: unmeasured` when no transcript is found, and never changes the verdict (source: assumption) — matches `scripts/run_usage capture` today.
- Q: `#709`–`#711` are "Wave 2 (v3.9.x)" in the intent — in scope? → A: yes, Stage 4 of this feature (source: brief — kickoff prompt).
- Q: Email registration (`dkify register`, intent Extension 2)? → A: out of scope for 005 (no task); registration is Track B's `POST /v1/community/register`, exercised directly in the joint E2E (source: brief — not in tasks.md).
- Q: `jev--v0.2.3` tag missing in dk-harnesses (`#732`)? → A: dkify fixes only its side (hydrate or fail closed); the tag is relayed to the dk-harnesses owner (source: assumption) — peer repo boundary.
