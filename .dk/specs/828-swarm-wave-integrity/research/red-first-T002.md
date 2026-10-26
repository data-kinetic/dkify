# Red-first record: T002 (writer tests)

File: `tests/unit/test_tasks_writers.py`. Six behaviour tests, each marked
`xfail(strict=True, raises=AssertionError, reason="red until T005: ...")` and each opening with
`assert hasattr(tasks, "set_row")` / `hasattr(tasks, "add_files")`, so the red is an AssertionError and never an AttributeError.
`text` passed to `set_row` starts at the task id; the checkbox and a held glyph before it are kept.

## Run 1: marked (as committed)

`.venv/bin/python -m pytest tests/unit/test_tasks_writers.py -q -p no:cacheprovider`

    xxxxxx   (6 xfailed, 0 unexpected passes)

## Run 2: `--runxfail` (shows why each is red)

`.venv/bin/python -m pytest tests/unit/test_tasks_writers.py -q -p no:cacheprovider --runxfail`

All 6 FAILED, each `AssertionError: assert False + where False = hasattr(tasks, 'set_row')` (or `'add_files'`):
`test_set_row_replaces_the_text_and_keeps_the_checkbox`, `test_set_row_refuses_an_unknown_id`,
`test_add_files_appends_to_the_last_clause_and_skips_declared_paths`, `test_add_files_adds_a_clause_to_a_row_without_one`,
`test_add_files_keeps_a_trailing_slash_path_and_a_description_that_quotes_a_marker`, `test_writers_are_atomic`.

## Tests are satisfiable

A throwaway reference implementation (kept outside the repository, loaded as a pytest plugin) made all 6 pass under
`--runxfail`, so the red is the missing writers and not a defective test. T005 writes the real ones and removes the markers.
