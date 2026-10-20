# Red-first runs: 742-product-model

## T018: the citation tests (`tests/unit/test_model_citations.py`)

Command, on v3.9.1 plus T001 and T003 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/unit/test_model_citations.py
uv run --frozen pytest --runxfail tests/unit/test_model_citations.py
```

Result: 4 xfailed, 1 passed. Each marker is `xfail(strict=True, raises=<the failure shown below>, reason="red until T020: …")`.

| Test | Pinned failure | Why it is red (with `--runxfail`) |
|---|---|---|
| `test_tests_entries_must_resolve` | `AssertionError` | `'jobs/digest: **Tests** names tests/test_a.py::test_digest, which is not there' in []`: v3.9 never checks `**Tests**:` entries |
| `test_a_lane_marker_is_not_a_citation` | `AssertionError` | v3.9 warns `[model: mid] is cited by 001-first … and by 002-second …` for two specs that only quote the lane marker `[model:mid]` |
| `test_a_detached_checkout_reports_the_overlap` | `AssertionError` | from `git switch --detach` the warning list is empty; the expected one names `jobs/digest`, `001-first on HEAD` and `002-second on 002-second` |
| `test_show_names_the_spec_that_last_changed_a_node` | `KeyError` | `KeyError: 'spec'`: v3.9's `model show` has no `spec` key |

Passing now, unmarked: `test_the_feature_branch_overlap_still_warns`, the control. The same two branches, checked from a feature branch, give the one warning v3.9 already gives. It stays green after T020.

The fourth test pins `KeyError` and not `AssertionError`, as the row names it: the first access is the missing key.
