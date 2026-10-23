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

## T019: the example repository, through the binary (`tests/acceptance/test_model_example.py`)

Command, on v3.9.1 plus T001, T003 and T018 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/acceptance/test_model_example.py
uv run --frozen pytest --runxfail tests/acceptance/test_model_example.py
```

Result: 5 passed, 1 xfailed.

Passing now, unmarked, because v3.9 already does these. They are the controls and the planted violations on the fixture:
- `test_a_clean_copy_passes_the_model_and_tags_legs`: the control. Both legs PASS.
- `test_code_changed_without_its_node_fails_the_check` (Done-when 1): a commit to `docs/notes.txt`, a file no node cites, passes; a commit to `src/job_a.py` fails the `model` leg with a finding naming `jobs/job-a` and `src/job_a.py`.
- `test_a_hand_edited_inventory_fails_and_the_renderer_restores_it` (Done-when 4): one changed inventory cell fails the `tags` leg naming `MODELGEN`, still failing once committed; `python3 scripts/model/jobs.py` and a commit pass it again.
- `test_a_config_change_never_rendered_fails`: a committed change to `config/jobs.json` fails the `model` leg naming `jobs/inventory` and `config/jobs.json`, and the `tags` leg; rendering and committing pass both.
- `test_two_branches_citing_one_node_warn` (Done-when 2): two feature branches whose specs cite `jobs/job-b` give one warning naming both, and the leg passes.

Red: `test_model_show_names_each_nodes_spec` (Done-when 3), `xfail(strict=True, raises=KeyError, reason="red until T020: …")`. With `--runxfail` it fails with `KeyError: 'spec'` on v3.9's `dkify --json model show jobs`, which prints the last commit and no spec.

The fixture is laid out as its README says: `dkify init`, then the config from the fixture, `dkify sync`, a base commit, the grounding placeholders replaced by the base commit, each of the two features committed with the nodes it changed, and `dkify model render`.
