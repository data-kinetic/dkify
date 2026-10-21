# Red-first run against v3.9's rename (T014)

Command, on this branch after `origin/main` (v3.9.1) was merged, with `src/` unchanged:

```
uv run --frozen pytest -rx tests/acceptance/test_feature_rename_cli.py tests/acceptance/test_feature_rename_records.py
uv run --frozen pytest --runxfail tests/acceptance/test_feature_rename_cli.py tests/acceptance/test_feature_rename_records.py
```

Result: 8 xfailed, 2 passed. Each red test carries `xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")`, and each fails by an assertion, never a `KeyError`.

| Test | Red until | Fails because (with `--runxfail`) |
|---|---|---|
| `test_headers_follow_in_the_template_form` | T016 | `AssertionError: tasks.md`: the first line is still `# Tasks: 003-team-reports`, and v3.9's rule misses the backticked `**Feature**:` value |
| `test_every_other_match_is_listed_by_group` | T018 | `'left as they are' in …` is false: v3.9 prints only `moved …`, `rewrote references …` and its note |
| `test_branch_is_left_alone_and_the_commands_are_printed` | T018 | the three commands are not in the output |
| `test_a_number_keeps_the_slug` | T019 | `.dk/specs/004-team-reports` is not a directory; the features are `001-other` and `003-004` |
| `test_a_taken_number_is_refused_naming_the_next_free` | T019 | `assert 0 == 1`: v3.9 renames into number 004, which a pushed branch holds |
| `test_done_when_task_verify_works_under_the_new_name` | T017 | `dkify --json tasks` exits 2: `branch 003-x is not a feature branch and no active feature is recorded` |
| `test_held_and_awaiting_merge_survive_and_history_stays` | T017 | T003 is `runnable`, not `held`: the blocked attempt stayed under `003-x` |
| `test_a_second_checkout_moves_only_its_records` | T017 | exit 1: `no single feature matches '003-x'; features: 004-x` |

Passing now, unmarked:
- `test_quoted_history_stays`: after the rename, the planted fixture, the quickstart's fenced command and the changelog's branch line are byte for byte unchanged, and `git diff --no-renames HEAD` names only files under the two feature folders;
- `test_a_find_and_replace_would_break_these`, the control: a plain replacement changes all three planted facts.

Removed from the earlier T003 to T005 files, because v3.9 or this re-scope covers them: `test_done_when_the_example_repository`, `test_number_only_keeps_the_slug_and_none_takes_the_next_free` (the number form is `test_a_number_keeps_the_slug`; v3.9 needs `<new>`), `test_paths_into_the_folder_follow_it`, `test_a_folder_never_committed_moves_without_a_commit`, `test_json_result_and_branch_commands`, `test_records_follow_and_others_stay`, `test_merged_head_and_unverified_swarm_flags_follow`, and all of `test_feature_rename_refusals.py`. v3.9's refusals are tested in `tests/unit/test_feature_rename.py`; the taken-number case moved into the CLI file.

Two details the row text left open:
- the records tests commit the staged move with the same pathspec command T018 will print, because T018 comes after T017;
- the feature folder in the records tests holds a tracked `spec.md`, because v3.9 decides between `git mv` and a plain move by whether `spec.md` is tracked.
