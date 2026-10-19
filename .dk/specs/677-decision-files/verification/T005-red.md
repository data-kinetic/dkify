# T005 red run

Unchanged code. `.gitattributes` is added to `BLOCKS` in `tests/acceptance/test_dogfood.py`; its planted-drift case is the one parameter marked `xfail(strict=True)` until T011. `uv run pytest --runxfail tests/acceptance/test_dogfood.py -p no:xdist`: 1 failed, 4 passed. The clean-checkout test (`test_dkifys_own_tree_is_what_its_scaffold_renders`) is unmarked: it holds today and must hold after T011 commits the render (SC-004). Failure lines:

```
E       FileNotFoundError: [Errno 2] No such file or directory: '/private/var/folders/50/fhpkhy0n1ld16tl3zyv641jh0000gn/T/pytest-of-pschloz/pytest-191/test_a_file_without_its_dkify_1/dkify/.gitattributes'
FAILED tests/acceptance/test_dogfood.py::test_a_file_without_its_dkify_block_is_drift[.gitattributes]
```
