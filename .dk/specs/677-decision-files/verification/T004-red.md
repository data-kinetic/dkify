# T004 red run

Unchanged code (`f6212585`). `uv run pytest --runxfail tests/acceptance/test_task_loop.py -p no:xdist -k gitattributes`: the undeclared case fails and shows the change absorbed into T001's commit (FR-013); the declared case passes before and after, so it carries no marker. The failing test is marked `xfail(strict=True)` until T011. Failure lines:

```
E       AssertionError: assert '.gitattributes' not in ' .dk/specs/...eletion(-)\n'
E         
E         '.gitattributes' is contained here:
E            .dk/specs/001-demo/tasks.md | 2 +-
E            .gitattributes              | 1 +
E         ?  ++++++++++++++
E            src/thing.py                | 1 +
E            3 files changed, 3 insertions(+), 1 deletion(-)
FAILED tests/acceptance/test_task_loop.py::test_undeclared_gitattributes_change_is_not_absorbed_by_an_open_task
```
