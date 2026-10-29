# Tasks: 850-escalations-28oct

Source: `spec.md`. One task per escalation row; only row 1 (#918) is written now. Rows 2–8 stay in the
spec and their GitHub issues until the owner rules on them (#916 needs four decisions, #917 follows it).

## Phase 1 — Row 1: #918, the red hint

- [x] T001 [US1] [kind:code] [model:mid] [fallback:premium] The red verify hint restores only the attempt's own files: `git restore --source=<attempt-ref> --` the task's saved paths, or `git apply .dk/runs/<run>/diff-at-failure.patch` when the attempt created a file; the old `git checkout <ref> -- .` is gone, and an unrelated dirty file survives the printed command (FR-001, FR-002, FR-003, SC-001, SC-002) — `src/dkify/taskrun.py`, `tests/acceptance/test_red_path.py`, `CHANGELOG.md`
- [x] T002 [kind:code] [model:mid] `main` asks the descriptor once on the way out, so a command whose reader left dies of SIGPIPE even when its output never reached the buffer's end (#948): the help path writes through `emit`, which swallows `EPIPE`, and `hooks.run` turns it into a `1`, so `dkify --help | head -0` exits 0 and `dkify hook brief` exits 1 where #655 promised 141; `main`'s `finally` asks `emit.reader_left()` after the flush and before the return, and dies of SIGPIPE when it is true — `tests/acceptance/test_closed_stdout.py` is the proof as it stands; `src/dkify/cli.py`, `src/dkify/hooks.py`, `CHANGELOG.md`
- [x] T003 [kind:code] [model:mid] `setup --sync-all` reports one outcome line per registered project and a summary naming the projects that need attention (a refused project carries its reason), `--fail-on-attention` makes the exit status non-zero only when such a project exists while the default stays 0, and `install.sh` ends on the same summary instead of a bare done (#920) — `src/dkify/scaffold.py`, `src/dkify/emit.py`, `src/dkify/cli.py`, `install.sh`, `tests/acceptance/test_setup_summary.py`, `CHANGELOG.md`
