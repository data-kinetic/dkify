# T003 red run

Unchanged code. `uv run pytest --runxfail tests/acceptance/test_init_sync.py -p no:xdist -k 'block or merge or lesson or numbered or gitattributes'`: 7 fail, 1 passes. The seven are marked `xfail(strict=True)`: six until T011 (no `.gitattributes` block: file missing, project line kept but no block, no symlink warning, `sync --check` finds no block to be missing, the lessons append conflicts) and one until T012 (init still seeds `.dk/memory/decisions.md`). The unmarked control `test_two_branches_that_each_append_a_numbered_decision_still_conflict` passes today and after (FR-012). Failure lines:

```
E       FileNotFoundError: [Errno 2] No such file or directory: '/private/var/folders/50/fhpkhy0n1ld16tl3zyv641jh0000gn/T/pytest-of-pschloz/pytest-174/test_init_writes_the_merge_att0/repo-python/.gita
E       assert (True and False)
E       AssertionError: assert ('# dk:generated:start' in '.dk/memory/lessons.md merge=text\n')
E       assert '.gitattributes is a symlink to docs/attrs' in ''
E           FileNotFoundError: [Errno 2] No such file or directory: '/private/var/folders/50/fhpkhy0n1ld16tl3zyv641jh0000gn/T/pytest-of-pschloz/pytest-174/test_sync_check_reports_a_miss0/repo-python/.
E       AssertionError: Auto-merging .dk/memory/lessons.md
E       assert 1 == 0
E       AssertionError: assert not True
FAILED tests/acceptance/test_init_sync.py::test_init_writes_the_merge_attributes_block
FAILED tests/acceptance/test_init_sync.py::test_sync_keeps_the_projects_lines_outside_the_block
FAILED tests/acceptance/test_init_sync.py::test_a_project_line_for_the_lessons_pattern_keeps_the_pattern_out_of_the_block
FAILED tests/acceptance/test_init_sync.py::test_a_symlinked_gitattributes_is_refused
FAILED tests/acceptance/test_init_sync.py::test_sync_check_reports_a_missing_and_a_stale_block_and_passes_after_sync
FAILED tests/acceptance/test_init_sync.py::test_two_branches_that_each_append_a_lesson_merge_and_keep_both
FAILED tests/acceptance/test_init_sync.py::test_a_new_project_gets_no_numbered_decisions_file
```
