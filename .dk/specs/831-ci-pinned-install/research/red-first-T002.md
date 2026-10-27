# Red-first run for T002 (FR-001 to FR-011)

Command: `uv run --frozen pytest tests/acceptance/test_ci_template.py -q` against the f87126ed template and `seed_ci`.

Marked run: `xxxxxxxxxxxxx.....xxxxx` — 18 xfail (strict, `raises=AssertionError`), 5 passed (the unmarked controls:
`test_the_check_step_fails_closed` x4 and `test_the_check_step_runs_the_real_check`), 0 failed.

Unmarked run (`--runxfail`), every new test fails by `AssertionError`; no `StopIteration`, no `KeyError`:

| Test | Marker | Failure |
|---|---|---|
| `test_every_dkify_reference_before_the_check_is_immutable` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_every_action_is_pinned_to_a_commit` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_nothing_is_installed_without_a_hash` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_the_template_installs_the_repositorys_uv` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_the_pin_step_refuses_a_disagreement` (5 cases) | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_a_failed_checkout_names_the_token` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_the_install_refuses_an_unbuildable_commit` | T003 | `assert 'DKIFY_COMMIT' in {}` |
| `test_the_template_commit_has_build_inputs` | T003 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_dkify_comes_from_the_pinned_commit` | T003 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_init_writes_the_pin_or_says_why_not` | T004 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_init_pins_ci_to_its_own_commit` | T004 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_init_warns_when_the_pin_disagrees` | T004 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_init_says_ci_needs_the_token` | T004 | `AssertionError: the template has no DKIFY_COMMIT` |
| `test_doctor_reads_the_rendered_commit` | T004 | `AssertionError: the template has no DKIFY_COMMIT` |

Note: every test is guarded by the `DKIFY_COMMIT` assertion first, so the red run proves the guard, not the deeper
assertions. The T004 render tests also stay red after T003 by their own assertions (old `seed_ci` writes no pin
when unstamped, no render, no note), which T003's author must confirm when removing the T003 markers.
