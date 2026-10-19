# T002 red run

Unchanged code (`scripts/decisions.sh` does not exist). `uv run pytest --runxfail tests/acceptance/test_decision_files.py -p no:xdist`: all 27 tests fail, each because `sh` cannot open the script (exit 127) or, for `dkify path --packaged scripts/decisions.sh`, because no such file is shipped. They are all marked `xfail(strict=True)` until T009; no control is unmarked, since a control needs the script to exit 0. Failure lines:

```
  14 E       AssertionError: sh: /Users/pschloz/Desktop/DataKinetic/dkify-repo/.claude/worktrees/decision-files/src/dkify/share/scripts/decisions.sh: No such file or directory
  11 E       assert 127 == 0
   7 E       AssertionError: assert 127 == 0
   3 E       assert 127 == 2
   2 E       AssertionError: assert (127 == 1)
   1 FAILED tests/acceptance/test_decision_files.py::test_two_branches_each_record_a_decision_and_merge_cleanly
   1 FAILED tests/acceptance/test_decision_files.py::test_this_repositorys_own_decisions_list_cleanly
   1 FAILED tests/acceptance/test_decision_files.py::test_the_script_is_found_through_dkify_path
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_an_old_number[D14]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_an_old_number[d14]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_an_old_number[D014]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_an_old_number[d014]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_a_file_by_full_id_date_slug_or_bare_slug[slack-ids]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_a_file_by_full_id_date_slug_or_bare_slug[D-2026-10-18-slack-ids]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_resolves_a_file_by_full_id_date_slug_or_bare_slug[2026-10-18-slack-ids]
   1 FAILED tests/acceptance/test_decision_files.py::test_show_refuses_an_ambiguous_slug_and_a_reused_number
   1 FAILED tests/acceptance/test_decision_files.py::test_show_exits_1_for_an_unknown_id_and_2_without_one
   1 FAILED tests/acceptance/test_decision_files.py::test_outside_a_dkify_project_it_exits_2
   1 FAILED tests/acceptance/test_decision_files.py::test_new_writes_the_decision_file
   1 FAILED tests/acceptance/test_decision_files.py::test_new_works_without_git_and_leaves_the_numbered_file_alone
```
