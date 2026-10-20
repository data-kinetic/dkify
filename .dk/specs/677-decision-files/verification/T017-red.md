# T017 red run

Unchanged `dk-auto.md` (step 6 adds only `.dk/specs/<feature>/`). `uv run pytest --runxfail tests/acceptance/test_decision_files.py -p no:xdist -k auto_commit`: 1 failed. After the step's own `git add … && git commit` the tree still holds the decision file `/dk-plan` wrote through `decisions.sh new`:

```
E       AssertionError: assert '?? .dk/memory/\n' == ''
E         + ?? .dk/memory/
FAILED tests/acceptance/test_decision_files.py::test_the_auto_commit_step_leaves_no_decision_file_behind
1 failed, 27 deselected
```
