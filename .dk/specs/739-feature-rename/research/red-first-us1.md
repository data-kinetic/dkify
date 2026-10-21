# Red-first run: US1, US2, US4 acceptance tests (T003)

Command, against 07e8476b plus T001 and T002 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/acceptance/test_feature_rename_cli.py
```

Result: 5 xfailed, 1 passed.
- XFAIL, each `AssertionError` (argparse rejects `rename`, so `dk(..., expect=0)` asserts on the exit code): `test_done_when_the_example_repository`, `test_number_only_keeps_the_slug_and_none_takes_the_next_free`, `test_paths_into_the_folder_follow_it`, `test_a_folder_never_committed_moves_without_a_commit`, `test_json_result_and_branch_commands`. The marker is `xfail(strict=True, raises=AssertionError, reason="red until T007: …")`, so any other exception fails the gate, and a test that starts passing fails it until T007 removes the marker.
- PASS, unmarked: `test_a_find_and_replace_would_break_these`, the control. A plain replacement of the name and of `feature 003` changes the fixture, the quickstart command and the changelog's branch line, which are the three planted facts. It stays green after T007.

The setup builds a repository with a feature `003-team-reports`, the three planted facts, a doc, a code comment, a quoted path and another feature's notes. `test_a_folder_never_committed_moves_without_a_commit` plants a feature folder that was never committed.

The file is `test_feature_rename_cli.py`, not `test_feature_rename.py` as the plan first named it: pytest collects tests by basename, and `tests/unit/test_feature_rename.py` (T002) has the same one, so the gate stopped with "import file mismatch" on the first try (T003 attempt 1, rolled back). The plan and tasks name the new path.
