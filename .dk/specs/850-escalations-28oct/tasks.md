# Tasks: 850-escalations-28oct

Source: `spec.md`. One task per escalation row; only row 1 (#918) is written now. Rows 2–8 stay in the
spec and their GitHub issues until the owner rules on them (#916 needs four decisions, #917 follows it).

## Phase 1 — Row 1: #918, the red hint

- [x] T001 [US1] [kind:code] [model:mid] [fallback:premium] The red verify hint restores only the attempt's own files: `git restore --source=<attempt-ref> --` the task's saved paths, or `git apply .dk/runs/<run>/diff-at-failure.patch` when the attempt created a file; the old `git checkout <ref> -- .` is gone, and an unrelated dirty file survives the printed command (FR-001, FR-002, FR-003, SC-001, SC-002) — `src/dkify/taskrun.py`, `tests/acceptance/test_red_path.py`, `CHANGELOG.md`
- [x] T002 [kind:code] [model:mid] `main` asks the descriptor once on the way out, so a command whose reader left dies of SIGPIPE even when its output never reached the buffer's end (#948): the help path writes through `emit`, which swallows `EPIPE`, and `hooks.run` turns it into a `1`, so `dkify --help | head -0` exits 0 and `dkify hook brief` exits 1 where #655 promised 141; `main`'s `finally` asks `emit.reader_left()` after the flush and before the return, and dies of SIGPIPE when it is true — `tests/acceptance/test_closed_stdout.py` is the proof as it stands; `src/dkify/cli.py`, `src/dkify/hooks.py`, `CHANGELOG.md`
- [x] T003 [kind:code] [model:mid] `setup --sync-all` reports one outcome line per registered project and a summary naming the projects that need attention (a refused project carries its reason), `--fail-on-attention` makes the exit status non-zero only when such a project exists while the default stays 0, and `install.sh` ends on the same summary instead of a bare done (#920) — `src/dkify/scaffold.py`, `src/dkify/emit.py`, `src/dkify/cli.py`, `install.sh`, `tests/acceptance/test_setup_summary.py`, `CHANGELOG.md`

## Phase 2 — Row 7: #936, the per-task ledger

- [ ] T004 [kind:code] [model:mid] [fallback:premium] `task verify` writes only its own tick file `.dk/specs/<feature>/memory/ticks/<task>.json` (feature, task, attempt, lane, model, agent, files, run_id, base, ts) and never `tasks.md`, so two lanes in two worktrees write no shared file and their commits merge without a conflict on the ledger; the host folds the ticks into `tasks.md` once (`swarm merge`, `heal --apply`) and the fold is idempotent, so a stale duplicate tick is one row and an older build that still ticks `tasks.md` in its lane keeps working (#936) — `src/dkify/ledger.py`, `src/dkify/runlog.py`, `src/dkify/taskrun.py`, `src/dkify/swarm.py`, `src/dkify/heal.py`, `tests/acceptance/test_task_loop.py`, `tests/acceptance/test_swarm.py`, `tests/unit/test_ledger.py`, `CHANGELOG.md`
