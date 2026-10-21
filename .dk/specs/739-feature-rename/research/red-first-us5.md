# Red-first run: US5 refusal tests (T005)

Command, against the merged head of 678-merged-head-gates plus T001 to T004 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/acceptance/test_feature_rename_refusals.py
uv run --frozen pytest --runxfail tests/acceptance/test_feature_rename_refusals.py
```

Result: 10 xfailed. Each carries `xfail(strict=True, raises=AssertionError, reason="red until T009: …")`.

With `--runxfail`, the eight parametrised refusal cases and the no-git case get past `expect=2`, because argparse itself rejects `rename` with exit 2, and fail on the remedy text: `AssertionError`, the output being `usage: dkify feature …: invalid choice: 'rename'`. That is why they are red for the right reason, and why each asserts the contract's remedy text and not only the exit code. The ambiguous-name test fails at `expect=1` (`dkify feature rename 003 -> 2`), also an `AssertionError`.

Planted conditions, one per case: a committed folder under the new name; a number taken by a spec on a pushed and fetched branch `topic/x`; a bad name and an equal name; a dirty tracked file; an open task of another feature; a `prepared` swarm manifest of the feature; a directory without git; a move left uncommitted (the already-moved path with a dirty tree). Each case snapshots every file outside `.git` (including `.dk/runs/`) by hash, the index, HEAD and the status before and after. The last test plants a second `003-…` folder, then a `pre-commit` hook that exits 1.
