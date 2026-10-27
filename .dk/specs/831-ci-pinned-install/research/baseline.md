# Baseline (T001)

Branch head 27a0ee5b on origin/main f87126ed (merge-base f87126edc81f9fc31cc3d2fceb76e8b1929f1d22), 2026-10-25.

- `src/dkify` non-blank Python lines: 18397 (CORE_LINES 20000).
- `pytest tests/acceptance/test_ci_template.py tests/acceptance/test_init_sync.py tests/acceptance/test_attribution_hook.py tests/test_capabilities.py -q`: passed.
- `research/repro_825.py` copied to `tests/acceptance/test_repro_825.py`, run, deleted by name: 4 failed (test_every_action_is_pinned_to_a_commit, test_nothing_is_installed_without_a_hash_or_the_index_switched_off, test_a_missing_token_is_named_before_the_checkout_fails, test_every_dkify_reference_before_the_check_is_immutable), as `repro-825.log` shows.
- `git cat-file -e <merge-base>:containers/dkify/build-constraints.txt`: succeeds, so the template commit T003 will use has the build inputs.
