# Feature memory: 002-context-mode-36

Short-lived context for this feature, read at the start of every session that works on it. The changelog (`changelog.md`) is the diary.

## Key constraints

- `.dk/memory/principles.md`; `AGENTS.md` conventions: stdlib only (+ lazy PyYAML), emit everything, exit codes 0/1/2/3, `DKIFY_HOME` in a temp dir in every test, never touch the real `~/.dk`.
- Core budget: `src/dkify` ≤ 12,100 non-blank lines (`tests/acceptance/test_budgets.py`, raised on main by #622); 11,433 used after the port to 3.7.2 (2026-10-09). Never raise it here (D004, brief AD-1). Only the session seam (taskrun, gates) and the guard change (hooks) go into core.
- Attribution: author `Dkify by Data Kinetic <dkify@datakinetic.com>`; trailer `Buy the ticket. Take the ride.` + `Co-Authored-By: Dkify <dkify@datakinetic.com>`; never a Claude line. Subjects `[DKDEVOPS-418] <type>(<scope>): …`.
- No version bump, no CHANGELOG edit. `capabilities.toml` changes with the code.
- Machine load rule (Philipp, 2026-10-06): one worker at a time; tests and gates at most 3 xdist workers; start a gate or test only when `sysctl -n vm.loadavg` 1-minute < 7 (re-check every 2 minutes, no busy loop); after each task no stray process from this worktree, no Docker leftovers. Local gates run with `DKIFY_BUDGET_SLACK=2` (house rule from 001; CI keeps 1.0).
- Context Mode safety: never `postinstall`, never `start.mjs`, `npm ci --ignore-scripts`, server name `plugin_context-mode_context-mode`, hooks prefixed with a per-session `CLAUDE_CONFIG_DIR`, `ctx_upgrade` denied, npm update check neutralised, nothing written to `~/.claude`; SC-4 differential snapshot before and after any live test.

## Important context

- Source of truth: `briefs/01-context-mode-36-lane.md` (amended in Step 0: R1 = A, R2 = C, R3 = B, decided by Philipp 2026-10-06).
- The run-sync hand-off is agreed and written: `contracts/run-usage-export.md` (dkify projects; dkify-ops, dk-os spec 014 S5, transports). Schema bytes from `058858bb` on both sides.
- X-G: Philipp's version router sends `dkify` in 3.6 projects to `dkify36` (v3.6.4); the launcher sets `DKIFY_VERSION=3.6` explicitly. Never touch the router or its installs. Owner step after merge: `uv pip install` the merged build into the `dkify36` environment.
- Main moved to `885b7b8f` (#611: plan-gate follows `cd` in shell writes); the branch was rebased onto it before any code.
- 2026-10-09: ported to 3.7.2 by merging `origin/main` `5f46d03d`; Philipp's router sends every `config.toml` project to 3.7.2 since 2026-10-08, and the launcher now exports the launcher's own `DKIFY_VERSION` line (3.7).
- The operator dkify is the worktree's own `.venv` (`.venv/dk` wrapper sets a private `DKIFY_HOME` under `.venv/dk-home`); the global `dkify` (3.0.0rc3 via the router) is never used or changed.

- Clarified 2026-10-06: one PR for the whole feature (stages as commit ranges; no stage closed here); launcher arm from `lanes.json` `flip.on_from`; Claude env = `CONTEXT_MODE_DIR`, `CTX_FETCH_STRICT=1`, `DKIFY_VERSION=3.6`; live checks minimal, on Haiku, using this operator session's own worker attempts.

- Plan 2026-10-06: decisions D006–D011 in `.dk/memory/decisions.md`; contracts `run-usage-export.md` (agreed), `task-usage.md`, `context-mode-session.md` (with the drafted upstream issue), `replay.md`. The harness imports `dkify.budget` (#607) and refuses without it. Pinned package facts verified from the 1.0.169 tarball (research R-08).

- New facts (coordinator, 2026-10-06 evening): X-A is dkify #612 (release/3.0, head aba75c92, CI green, not merged) — the vendored schema stays from 058858bb until its merge sha arrives. X-B is dk-os #108 (ready, CI green, Nick reviewing), matching contracts/run-usage-export.md; it exits 2 until DK-OS advertises dk.run.sync.v3. X-D/X-E: dkify #607/#609/#610 CI-green on main; #610 keeps core at 12,000 exactly, `dkify clean` in `scripts/dk_clean.py`, Docker reaping opt-in via `[gates] teardown`.
- The session hit a usage limit after T009's verify; on resume the T009 lane (done, green) was reported and merged through `swarm report`/`swarm merge`, not aborted.

## Open questions

- [x] X-A: replaced by #617 (R0 on main, merged 2026-10-07); D012.
- [ ] X-C: dk-os 012's 3.x-era replay selection (T059, then T021 on 10-13) — not built on 2026-10-09 (philipp).
- [x] X-D: dkify#607 merged 2026-10-07 (3.7.0).
- [ ] X-B: DK-OS staging accepts and serves dk.run.v3 (dk-os 012 S1-deploy, S2) and a read key exists (O-2); dk-os #108 (run-sync) merged 2026-10-07.
- [ ] R3's Elastic-2.0 ruling (Philipp, with whoever rules on licences).

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Contracts: `contracts/run-usage-export.md` (+ those the plan adds)
- Blockers: `memory/blockers.md`
