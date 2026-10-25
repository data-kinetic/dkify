# Red-first record: T002 (FR-001 to FR-004)

Tests: `tests/acceptance/test_tasks_graph_stage.py` (new block "unclosed stage signal (830, T002)") and
`tests/unit/test_stage.py` (new block at the end). Run on the tree before T004 (no `src/` change).

Command: `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_tasks_graph_stage.py tests/unit/test_stage.py`

## Normal run

`..............xxx.................xx`: 0 failed, 5 xfailed (strict, `raises=AssertionError`), the rest passed,
including the unmarked control `test_open_stages_with_unlanded_tasks_are_not_unclosed`.

## With `--runxfail`

The same 5 tests fail, each with an `AssertionError` (never AttributeError, KeyError or TypeError):

| Test | Failure |
|---|---|
| `test_stage_status_names_a_stage_whose_tasks_all_landed_but_never_closed` | `payload.get("unclosed")` is `None`, expected the Stage 1 entry |
| `test_an_unclosed_stage_with_evidence_is_ready` | `entries` is `None` |
| `test_an_unsigned_sign_off_is_what_it_waits_on` | `entries` is `None` |
| `test_close_and_unclosed_share_one_rule` | `assert hasattr(stage, "blocking")` is False |
| `test_candidates_from_stage_status_alone` | `assert hasattr(stage, "candidates")` is False |

## Notes

- The control seeds the fixture with T001 unticked: with the fixture exactly as is, Stage 1 (T001, T002) has
  all rows landed, so by FR-001 it is itself unclosed. An unlanded Stage 1 row is what makes it a control.
- The sign-off test removes T002's attempt from `.dk/runs/tasks.jsonl` so T002 is held, not landed.
