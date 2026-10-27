# Implementation plan: gates run with the build caches off

**Feature**: `845-gate-cache-off`   **Spec**: `spec.md`   **Date**: 2026-10-27

## Summary

`gates.gate_env` is the one place every gate's (and the teardown's) environment is built: `run_all` calls it, and `run_one`/`budget_env` only add the grant to that dict. Add two entries there, and append `-count=1` to `GOFLAGS` for Go's test cache (added 27 Oct with T005 and T006). About +4 core lines. The change stays inside `gate_env`; spec 833 (`configured()`, `cmd_list`) and PR #906 change other functions of `gates.py`.

## The budget question

None: +4 against `CORE_LINES = 20000` (main 18,542).

## Sources (read 2026-10-27)

- Turborepo, system environment variables (https://turborepo.dev/docs/reference/system-environment-variables): `TURBO_FORCE` - "runs all tasks in full and skips all caching", value `true`; flags override it. `TURBO_CACHE` is listed with the `--cache` syntax but that page does not list the values, and the `run` reference does not document it.
- Turborepo `run` reference (https://turborepo.dev/docs/reference/run): `--force` "ignore existing cached artifacts and re-execute all tasks"; `TURBO_FORCE` sets the same; `--no-cache`/`--remote-only` deprecated in favour of `--cache`. `--force` also overwrites existing task caches, which is the safe direction.
- Nx environment variables (https://nx.dev/docs/reference/environment-variables): `NX_SKIP_NX_CACHE` and `NX_DISABLE_NX_CACHE` are aliases, "rerun the tasks even when the results are available in the cache"; `NX_NO_CLOUD` only stops Nx Cloud and says nothing of the local cache.
- Go (go1.27.3, `go help test` and `go help environment`, read 2026-10-27): a test result is replayed as `(cached)` when every flag is a "cacheable" one; "The idiomatic way to disable test caching explicitly is to use -count=1." `GOFLAGS` is "a space-separated list of -flag=value settings to apply to go commands by default, when the given flag is known by the current command"; command-line flags are applied after it. `GOCACHE=off` is refused since Go 1.12 ("build cache is disabled by GOCACHE=off, but required").
- Probe on go1.27.3 (27 Oct, a one-test module, its own GOCACHE): the second plain `go test ./...` printed `(cached)`; with `GOFLAGS=-count=1`, and with `GOFLAGS='-mod=mod -count=1'`, it ran the test; `go vet ./...` with `GOFLAGS=-count=1` exited 0; `GOFLAGS='-count=3 -count=1'` ran; an inline `GOFLAGS= go test ./...` replayed the cache.
- Not verified here: that turbo 1.x honours `TURBO_FORCE` (its CLI has had `--force` with that env since the 1.x clap rewrite, but no source read pins the version). T001's fake turbo proves only dkify's side. Say so in the CHANGELOG-free notes of T004.

## Technical context

| | |
|---|---|
| Language | Python >= 3.12 stdlib |
| Testing | `tests/unit/test_gates.py` (`_run` runs a `Gate` through `run_one` with `gate_env` on a tmp dir; no git needed) |
| Constraints | one function; no new key; the command text is untouched |

## Principles check

- **2 Verify before done**: planted fake `turbo`/`nx` tests are red on main. **5 Consumer contracts**: gate output, records and config are unchanged; only the child environment gains two names.

## Project structure

```
src/dkify/gates.py                    gate_env
tests/unit/test_gates.py              planted turbo and nx tests, control
src/dkify/share/config.defaults.toml  [gates] comment
CHANGELOG.md, capabilities.toml
```

## Design

```python
CACHE_OFF = {"TURBO_FORCE": "true", "NX_SKIP_NX_CACHE": "true"}  # next to SCRUBBED_ENV

def gate_env(...):
    ...
    env.update(CACHE_OFF)           # after the scrub, before the context
```

Tests: a helper writes an executable `bin/turbo` (and `nx`) shell script into `tmp_path`, prepends it to `PATH` with `monkeypatch`, and deletes any inherited `TURBO_FORCE`/`NX_SKIP_NX_CACHE`. The script: `if [ "$TURBO_FORCE" = true ]; then echo "FAIL: real run found an error"; exit 1; fi; echo "FULL TURBO (30 cached)"; exit 0`. The gate is `Gate("t", "turbo run test")`. Cases: red/green by the change (turbo, nx); inherited `TURBO_FORCE=false` is overridden (outcome fail); control `TURBO_FORCE=false turbo run test` passes.

### Go's test cache (T005, T006)

```python
    env.update(CACHE_OFF)
    env["GOFLAGS"] = f"{env.get('GOFLAGS', '')} -count=1".strip()  # go test never replays a cached result
```

Appending keeps a project's own entries (`-mod=vendor`); a second `-count` is harmless (the last wins). The preset's `go test ./...` is left as it is, so `[gates] extra` and lane gates that run `go test` are covered too. Tests: a fake `go` script (`case " $GOFLAGS " in *" -count=1 "*) echo FAIL; exit 1;; esac; echo "ok  probe (cached)"`) for red/green; `gate_env` with `GOFLAGS=-mod=vendor` in its base; a real-go case that is skipped where `go` is absent and runs in the gate with go 1.27.3 first on PATH (the lead's gate wrapper takes `EXTRA_PATH`); control `GOFLAGS= go test ./...` passes.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261027-gate-caches-off: `gate_env` sets `TURBO_FORCE=true` and `NX_SKIP_NX_CACHE=true` for every gate | Owner ruling "Caches off" (27 Oct); a replayed pass proves nothing about the tree (#877, #834) | `--force` appended to commands (breaks quoting, other tools); `TURBO_CACHE` (values undocumented); `NX_NO_CLOUD` (leaves the local cache) |
| 2 | D-20261027-gate-caches-override: dkify overrides an inherited value; a project opts back in with an inline assignment in the gate's `run` | the ruling says caches off in gates; an environment variable set in a shell is invisible to review, a `run` line is not | respecting the inherited value (the user's shell would silently re-enable the replay); a config key (new surface for one line) |
| 3 | D-20261027-go-test-cache-off: `gate_env` appends `-count=1` to `GOFLAGS`, keeping the project's own entries | Philipp's "Caches off" covers every preset's runner (coordinator, 27 Oct); `go test` replays a cached pass as `(cached)`; `-count=1` is Go's documented idiom and other go commands ignore it | rewriting the preset to `go test -count=1 ./...` (misses `extra` and lane gates; the command text stays untouched); `GOCACHE=off` (refused since Go 1.12); replacing `GOFLAGS` (drops a project's `-mod=vendor` and the like) |

## Risks

- Gates get slower on monorepos that relied on the cache. Intended by the ruling; the opt-in is one inline assignment per gate.
- A turbo `TURBO_FORCE` also writes (overwrites) cache entries: harmless.
- Go gates rerun every test instead of replaying: slower on large Go projects, intended by the ruling; the opt-in is `GOFLAGS=` (with the project's own entries) in the gate's `run`.
