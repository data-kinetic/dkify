# T005: local proof (2026-10-27)

Head: `646de478` (T001 to T004 landed). Merge base with `origin/main`: `aac4d8c5`.

## Full gate

The full-gate result is the verify of this row (T005), which the lead queues. It was not run here.

## Core line budget

- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_budgets.py` (includes `test_core_line_budget`): 7 passed.
- `src/dkify` non-blank Python lines on this head: 18577. On aac4d8c5: 18542 (T001).
- Delta against the merge base: +35 (plan estimate +22). Cap 20,000; headroom 1,423.
- Why +13 over the plan: T003 kept `dkify app check --only pin` working without a schema. It is the PLATFORM-PIN tag's own
  check, so a published but unpackaged pin must not turn into exit 2 (test
  `test_only_pin_needs_no_schema_for_a_published_unpackaged_tag`).

## Wheel

`uv build --wheel --out-dir <scratch>/843-proof/wheel` (outside the repository) built `dkify-3.10.1-py3-none-any.whl`.
`python3 -m zipfile -l` lists both pinned schemas:

```
dkify/share/contracts/dkav3.app.v1.schema.json 2020-02-02 00:00:00         5902
dkify/share/contracts/platform-v1.1.0/dkav3.app.v1.schema.json 2020-02-02 00:00:00         6870
```

The first is the earlier pinned (platform-v1.0.0) schema, the second the new one. The `wheel` directory was deleted by its
exact path. The build left nothing in the worktree (no `build/`, no `*.egg-info`; `git status --short` showed no new path).

## Corpus and licensing tests

The corpus tests live in `tests/unit/test_app_check.py` (the corpus cases and `test_the_corpus_is_whole`, plus T002's and T003's tests).

- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_app_check.py`: 45 passed.
- `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_licensing.py`: 13 passed.

## T002's four behaviour tests on aac4d8c5 and on this head

Extract: `git archive aac4d8c5 | tar -x -C <scratch>/843-proof/extract`; this head's `tests/unit/test_app_check.py` copied over
the extract's copy; run from the extract with `PYTHONPATH=<extract>/src` and the worktree's interpreter, selecting the four
tests with `-k`.

```
extract: dkify from <scratch>/843-proof/extract/src/dkify/__init__.py
this head: dkify from <worktree>/src/dkify/__init__.py
```

| Test | aac4d8c5 | this head |
|---|---|---|
| `test_a_v1_1_0_app_is_accepted_without_committed_assets` | FAILED `assert 1 == 0` (`schema /database/needs/0/role_identifiers: is not allowed here`) | passed |
| `test_an_unpackaged_tag_exits_2_and_says_how_to_pin` | FAILED `assert 1 == 2` (same false finding) | passed |
| `test_a_releases_asset_is_the_schema_after_its_sha256sums_check` | FAILED `assert 1 == 0` (same) | passed |
| `test_an_asset_that_misses_its_sha256sums_is_not_used` | FAILED `assert 1 == 2` (same) | passed |

Four failed, each through `AssertionError`, on aac4d8c5; four passed on this head. The extract and the copied test file were
deleted by their exact paths afterwards.
