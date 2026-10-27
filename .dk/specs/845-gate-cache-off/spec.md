# Feature specification: gates run with the build caches off

**Feature**: `845-gate-cache-off`   **Branch**: `845-gate-cache-off`   **Created**: 2026-10-27
**Input**: data-kinetic/dkify#877, part 1 (and its closed duplicate #834). After a task deleted 39k lines, the tsc and test gates passed on a turbo "FULL TURBO" cache replay (30 cached, 189 ms); #834 is the same failure from the other side: turbo's cache hid 538 typecheck errors until a fresh `bun install` invalidated it. dkify has no cache handling. Owner ruling (Philipp, 27 Oct): "Caches off" - dkify gates run with the turbo and nx caches off. The coordinator confirmed on 27 Oct that the ruling covers every preset's test runner: `go test` replays a cached pass as `(cached)`, so Go's test cache is off too (FR-005). Part 2 of #877 (verify proves the row's declared tests ran) is a separate spec, 846.

## User scenarios

### US1 - A gate never passes on a replayed result (P1)

**Acceptance scenarios**:

1. **Given** a project whose gate runs `turbo run test`, **When** the gate runs, **Then** `TURBO_FORCE=true` is in its environment, so turbo re-executes the task and a real failure fails the gate.
2. **Given** a project whose gate runs `nx test` (or `nx run-many`), **Then** `NX_SKIP_NX_CACHE=true` is in its environment.
3. **Given** the user's shell already sets `TURBO_FORCE=false` (or any other value), **Then** the gate still gets `true`: the ruling is caches off in gates.
4. **Given** a gate whose `run` sets the variable itself (`TURBO_FORCE=false turbo run test`), **Then** the project's cache is on for that gate: the command's own assignment wins over the environment, and a reviewer sees the choice in the config.
5. **Given** a Go project whose gate runs `go test ./...` (the `go` preset), **Then** `GOFLAGS` carries `-count=1` after any entries the environment already had, so `go test` reruns every test instead of printing `(cached)`; a gate whose `run` sets `GOFLAGS=` itself gets the cache back, as in 4.

### Edge cases

- Every gate gets the two variables, whether it comes from a preset, `extra`, or a lane's `gate.lane` selection, and so does the teardown command (same environment function); a tool that does not read them ignores them.
- A project that does not use turbo, nx or go sees no change.
- Python and Rust have no test-result cache to turn off: pytest reruns every test unless asked for `--lf`, and `cargo test` caches compiled artifacts, not results. Other go commands (`go vet`, `go build`) ignore `-count`, because GOFLAGS entries apply only where the command knows the flag.
- Remote caches are covered: turbo's `TURBO_FORCE` skips all caching, and nx's `NX_SKIP_NX_CACHE` reruns tasks even when results are in the cache.

## Requirements

- **FR-001**: `gates.gate_env` MUST set `TURBO_FORCE=true` and `NX_SKIP_NX_CACHE=true`, overriding any inherited value. *(US1)*
- **FR-002**: A command's own inline assignment of either variable MUST win (no wrapper, no scrubbing of the command). *(US1)*
- **FR-003**: The user-facing gate documentation (`[gates]` in `config.defaults.toml`) and `CHANGELOG.md` MUST say caches are off in gates and how a project opts back in. *(US1)*
- **FR-004**: No doctor code, no configuration key, no dependency; `src/dkify` within `CORE_LINES` (estimate +4). *(all)*
- **FR-005**: `gates.gate_env` MUST append `-count=1` to `GOFLAGS`, keeping the entries already there, so `go test` never replays a cached result; a command's own `GOFLAGS=` assignment wins, as in FR-002. *(US1)*

## Success criteria

- **SC-001**: A fake `turbo` on PATH that prints `FULL TURBO` and exits 0 unless `TURBO_FORCE` is `true` makes a `turbo run test` gate fail with the change and pass on main; the same for a fake `nx` and `NX_SKIP_NX_CACHE`.
- **SC-002**: The control gate `TURBO_FORCE=false turbo run test` passes; an inherited `TURBO_FORCE=false` does not.
- **SC-003**: The full gate passes.
- **SC-004**: A fake `go` that prints `(cached)` and exits 0 unless `GOFLAGS` holds `-count=1` makes a `go test ./...` gate fail with the change and pass on main; an inherited `GOFLAGS=-mod=vendor` reaches the gate as `-mod=vendor -count=1`; with go 1.27.3 on PATH, a warmed real `go test ./...` gate prints no `(cached)`; the control `GOFLAGS= go test ./...` passes.

## Clarifications

### Session 2026-10-27

- Q: Override a value the user already set? -> A: Yes. The ruling is "caches off" in gates; a project that wants the cache writes it in the gate's `run`, where review sees it. (source: owner ruling 27 Oct, recorded as an assumption for the override part)
- Q: Also `--force` in the command, or `TURBO_CACHE`? -> A: No. The documented turbo switch is `TURBO_FORCE`; `TURBO_CACHE` is listed without its accepted values. Rewriting commands would break quoting and non-turbo gates. (source: assumption)
- Q: Does this make verify prove the declared tests ran? -> A: No, that is spec 846. (source: issue)
- Q: Does "caches off" cover Go's test cache? -> A: Yes. `go test` replays a cached pass, which proves nothing about the tree: the failure of #877. It is turned off with `-count=1` in `GOFLAGS`, the idiom `go help test` names. Python and Rust keep no result cache. (source: owner ruling 27 Oct; scope confirmed by the coordinator 27 Oct)
