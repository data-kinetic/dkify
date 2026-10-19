# Red-first records

## T002: the control (green on `f6212585`, by design)

`uv run pytest -v -p no:xdist tests/acceptance/test_merged_head_gates.py` on unchanged code: 6 passed.
`test_no_false_alarms[...]` for six shapes, each ending with no `NOT VERIFIED` in `dkify tasks` and `merged_head` absent from `dkify --json tasks`:
`spec_only`, `main_advanced`, `sibling_merge`, `lane_merge`, `fast_forwarded`, `amended`. No `xfail` marker: it passes before and after the feature (FR-007, SC-003).

## T003: unit tests, red until T004

Unchanged `gates.py` (`f6212585`). `uv run pytest -rx --runxfail tests/unit/test_gates.py -p no:xdist`: the 7 new tests fail, each with `AttributeError` (the marker pins `raises=AttributeError`, so a typo or an import error is not mistaken for red); the 23 existing tests pass:

```
E       AttributeError: module 'dkify.gates' has no attribute 'record_full'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
E       AttributeError: module 'dkify.gates' has no attribute 'merged_head'
FAILED tests/unit/test_gates.py::test_record_full_appends_one_line_per_run - ...
FAILED tests/unit/test_gates.py::test_merged_head_rule_table - AttributeError...
FAILED tests/unit/test_gates.py::test_merged_head_other_shapes_of_history - A...
FAILED tests/unit/test_gates.py::test_merged_head_fast_forward_and_a_branch_inside_main
FAILED tests/unit/test_gates.py::test_merged_head_red_run_is_named_and_the_newest_decides
FAILED tests/unit/test_gates.py::test_merged_head_ignores_a_red_swarm_run_and_undecisive_runs
FAILED tests/unit/test_gates.py::test_merged_head_without_a_default_branch_or_a_merge_base_or_runs
```

## T005: gates run and swarm merge record full runs, red until T006

`gates.py` has record_full (T004) but no writer calls it. `uv run pytest -rx --runxfail tests/acceptance/test_merged_head_gates.py -p no:xdist`: 4 fail with `AssertionError` (pinned by `raises=`), the T002 control passes. Failure lines:

```
E       assert 0 == 1
E        +  where 0 = len([])
E        +    where [] = full_lines(<test_task_loop.Repo object at 0x10416f020>)
E       AssertionError: assert (False)
E        +  where False = is_file()
E        +    where is_file = PosixPath('/private/var/folders/50/fhpkhy0n1ld16tl3zyv641jh0000gn/T/pytest-of-pschloz/pytest-320/test_a_changed_only_gate_on_a_0/seen.txt').
E       assert 0 == 1
E        +  where 0 = len([])
E        +    where [] = full_lines(<test_task_loop.Repo object at 0x1041d3950>)
E       assert 0 == 1
E        +  where 0 = len([])
E        +    where [] = full_lines(<test_swarm.Repo object at 0x1041b97f0>)
FAILED tests/acceptance/test_merged_head_gates.py::test_gates_run_records_only_a_clean_full_run
FAILED tests/acceptance/test_merged_head_gates.py::test_a_changed_only_gate_on_a_clean_tree_checks_the_branch_since_the_fork
```

## T007: the surfaces, red until T008 and T009

Planted: #708's gate `both` fails only when `from_main.txt` and `from_feature.txt` both exist; the setup is valid, since `dkify gates run` already exits 1 on the merged tree today. `gates.merged_head` exists (T004) but no surface calls it. `uv run pytest --runxfail tests/acceptance/test_merged_head_gates.py -p no:xdist`: 6 fail with `AssertionError` (5 until T008: tasks, stage close, rebase, newest-run-decides, task verify after the merge, swarm reported once; 1 until T009: dashboard, digest). The T002 control and the T005 tests pass. Failure lines:

```
E       AssertionError: assert 'NOT VERIFIED: HEAD took in origin/main at 4fcd481a172d (a merge or a rebase) after the last run of every gate' in '001
E       AssertionError: assert 'NOT VERIFIED: HEAD took in origin/main at d686a62c69b1' in '001-demo\nID     STATE            PH  DESCRIPTION         
E       AssertionError: assert 'NOT VERIFIED: gate both failed on 71682df14443' in '001-demo\nID     STATE            PH  DESCRIPTION                 
E       AssertionError: assert 'NOT VERIFIED: HEAD took in origin/main at 68fff284c80e' in '001-demo\nID     STATE            PH  DESCRIPTION         
E       AssertionError: assert 'absent' is None
E       AssertionError: assert False
FAILED tests/acceptance/test_merged_head_gates.py::test_merge_of_main_is_not_verified_until_a_green_full_run
FAILED tests/acceptance/test_merged_head_gates.py::test_rebase_onto_main_is_not_verified
FAILED tests/acceptance/test_merged_head_gates.py::test_a_red_full_run_names_the_gate_and_the_newest_run_decides
FAILED tests/acceptance/test_merged_head_gates.py::test_a_full_task_verify_after_the_merge_clears_it
FAILED tests/acceptance/test_merged_head_gates.py::test_a_swarm_full_run_counts_and_a_red_one_is_reported_once
FAILED tests/acceptance/test_merged_head_gates.py::test_dashboard_and_pr_digest_carry_the_line
```
