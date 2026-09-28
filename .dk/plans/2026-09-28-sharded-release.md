# Sharded release suite: build once, test the exact bytes in six shards

release.yml's single `package` job runs ~6,000 tests on a 2-core runner: ~65 min.
ci.yml already runs the same wheel suite in six shards in ~12 min.

## Steps

1. **release.yml** — split into:
   - `build`: version check, tested-first tag gate (before building), build-release.py,
     upload the candidate (`dkify-candidate-<sha>`: wheel, sdist, commands-digest,
     release.json, SHA256SUMS).
   - `test` (matrix shard 1..6, fail-fast off): download the candidate, check its
     SHA256SUMS, install the exact wheel non-editable (same extras), run
     `--shard=N/6 -n auto --dist worksteal -p no:cacheprovider` under `env -u PYTHONPATH`.
   - `gates`: download the same candidate, install it, pinned Goose 1.50.0 render,
     offline standalone acceptance; upload the acceptance JSON.
   - `package` (`if: always()`, needs build/test/gates): fail unless every need is
     `success`; download candidate + acceptance, verify, rewrite SHA256SUMS, upload
     `dkify-package-<sha>`. Name stays `package` for ruleset 24096332.
   - `pilot` needs `package`, unchanged.
2. **tests/test_release_workflow.py** — shards 1..6, each installs the downloaded
   artifact non-editably under `env -u PYTHONPATH`; `package` needs all and fails on a
   non-success need; `pilot` needs `package`; only `build` runs build-release.py / `-m build`.
3. **docs/release-baseline.md** — the sharded flow, ~15 min, reruns only via
   "Re-run failed jobs" on the same run.
4. Verify: actionlint, release/provenance tests, full editable suite.
