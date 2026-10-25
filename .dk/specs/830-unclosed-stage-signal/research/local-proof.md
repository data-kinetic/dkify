# Local proof (T008), 2026-10-25, head 758cc7e8 (after T007)

- Gates: `dkify task verify T008` runs the project's gates (lint, typecheck, tests including `test_core_line_budget`) on this head through the verify-slot wrapper; rows T001-T007 passed the same gates. This row records that result itself; no full suite was run separately for this file. T004's first verify was red on an unrelated timing test, `test_a_run_past_its_wall_limit_loses_its_whole_group_and_the_next_case_waits_for_cleanup` in `tests/unit/test_context_mode_replay.py`, which passed alone and on the second verify.
- Core lines (SC-004): 18437 non-blank Python lines in `src/dkify` (18,397 on f87126ed, T001): delta +40. `CORE_LINES` is unchanged.
- `git diff f87126ed -- src/dkify/doctor.py src/dkify/config.py` (FR-008): empty (0 bytes).
- `research/repro_824.py` copied to `tests/acceptance/test_repro_824.py`, run, deleted by that exact name: `2 passed` (before: 2 failed, `research/repro-824.log`). `git status` shows no trace of it.

## `dkify hook brief` wall time (SC-003 neighbourhood)

Method as in baseline.md (10 runs each after a warm-up of 3, median, `time.perf_counter` around the subprocess, same fixture shape, branch `001-demo`, T002 done on a merged commit). Without candidate: pointer Stage 1. With candidate: pointer Stage 2, Stage 1 all landed and not closed. For a fair comparison under today's load, "before" is the unmodified f87126ed `src` (extracted with `git archive`, selected by `PYTHONPATH`, confirmed by `dkify.__file__`), "after" is this head; before and after runs alternated. Two full passes; the machine was loaded, `vm.loadavg` 14.3 / 15.6 / 12.4 at the start of the first pass and 13.8 / 15.4 / 12.4 at the start of the second (a third, noisier pass at load 11.4 gave the same picture; one outlier of 3.5 s in it was load).

| case | f87126ed pass 1 | f87126ed pass 2 | this head pass 1 | this head pass 2 |
|---|---|---|---|---|
| without candidate | 31.7 ms | 30.4 ms | 39.0 ms | 37.3 ms |
| with candidate | 31.2 ms | 31.2 ms | 58.0 ms | 55.8 ms |

(medians; ranges 28-37 ms before, 36-66 ms after.) T001's idle-machine numbers were 23.6 / 23.5 ms on main, so absolute times today are higher by load; the before/after difference is the reading.

- Importing `dkify.stage` costs a few ms whenever `stage-status.md` exists, even with no candidate: about +7 ms here (T005 measured 7-9 ms).
- With a candidate the brief adds the `git rev-list` landing check: about +25 ms over the unmodified source, about +18 ms over the no-candidate case on this head. This is a real, measured cost on a candidate only; a feature with no candidate runs no `rev-list` (SC-003, asserted by the T003 shim test).
- Hook-internal time (the handler alone, in process, as `HOOK_BUDGET_MS` measures it, which excludes interpreter startup): first call including the `dkify.stage` import 7.0-7.4 ms without candidate and 23-25 ms with candidate (f87126ed: 0.7-1.1 ms); warm repeats 0.1-0.2 ms and 7.1-7.3 ms. Both are well inside `HOOK_BUDGET_MS` (80 ms, `src/dkify/hooks.py`).
- Honest reading: the brief is no longer constant-time against main; it is slower by about 7 ms (no candidate) and about 25 ms (candidate), under load, and stays well inside its 80 ms handler budget.
