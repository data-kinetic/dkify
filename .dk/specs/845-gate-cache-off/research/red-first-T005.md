# Red run (T005), head bc81a58b (T002 landed: turbo and nx off, Go's cache not yet)

New in `tests/unit/test_gates.py`, after `test_a_gate_can_turn_its_own_cache_back_on` (FR-005, SC-004). The helper `_fake_go` is `_fake_cache_tool` for Go: a `go` script that prints `ok  probe (cached)` and exits 0 unless `GOFLAGS` holds `-count=1` as an entry, then prints a failure and exits 1; the inherited `GOFLAGS` is deleted. Three tests are `xfail(strict=True, raises=AssertionError, reason="red until T006: ...")`:

- `test_a_go_gate_does_not_pass_on_a_cached_test_result` (`go test ./...` must give `fail`, exit 1)
- `test_a_projects_own_goflags_are_kept` (`gate_env` with `GOFLAGS=-mod=vendor` in its base must give `-mod=vendor -count=1`)
- `test_a_real_go_test_is_not_replayed_from_its_cache` (skipped where `go` is not on PATH; the real tool, a one-test module in `tmp_path/mod`, `GOCACHE` and `GOPATH` under `tmp_path`, `GOTOOLCHAIN=local`, `GOFLAGS` removed by monkeypatch; one plain `go test ./...` warms the cache, then the gate `go test ./...` must pass with no `(cached)` in its log)

Control, unmarked, passes now: `test_a_go_gate_can_turn_its_own_test_cache_back_on` (`GOFLAGS= go test ./...` passes).

## Runs

1. go absent from PATH (`uv run --frozen pytest -p no:cacheprovider tests/unit/test_gates.py -rs`): `33 passed, 1 skipped, 2 xfailed`; `SKIPPED tests/unit/test_gates.py:269: go is not on PATH` (the real-go case).
2. `PATH=$HOME/.local/share/dk-chief-of-staff/tools/go1.27.3/bin:$PATH`, same file: `33 passed, 3 xfailed` (the real-go case runs on go1.27.3 and is red, not skipped).
3. Same PATH with `--runxfail`, `-k "go or goflags"`: the three marked tests fail, each through an assertion, none through an error:
   - `test_a_go_gate_does_not_pass_on_a_cached_test_result`: `assert ('pass', 0) == ('fail', 1)`
   - `test_a_projects_own_goflags_are_kept`: `assert '-mod=vendor' == '-mod=vendor -count=1'`
   - `test_a_real_go_test_is_not_replayed_from_its_cache`: `assert '(cached)' not in <gate log>`; the log holds `ok  probe  (cached)`: the warmed real cache is replayed because `gate_env` leaves `GOFLAGS` alone.
   The control passes in the same run.

The tests assert nothing about timing; the subprocess of the warm run has a 600 s timeout.
