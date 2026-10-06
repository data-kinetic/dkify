# Research: 002-context-mode-36

Each entry: the question, the decision, the rationale and the alternatives. Everything marked
"verified" was read or run on 2026-10-06, read-only, on Philipp's Mac (Claude Code 2.1.288 to
2.1.291, Node 26.7.0, npm 11.19.0, 14 cores). The brief's own "Transcript facts" table is the
evidence for R-01 to R-04 and is not repeated.

## R-01 — Which file holds an attempt's usage?

- **Decision**: the session file (main, or one `subagents/agent-*.jsonl`) that contains the
  attempt's own `… task verify <T>` (or `task abandon <T>`) shell call, the latest such call inside
  the attempt window `[ts − duration_ms, ts]`. Files are found by session id only:
  `<root>/*/<sid>.jsonl` and `<root>/*/<sid>/subagents/agent-*.jsonl`, where `<root>` is
  `$CLAUDE_CONFIG_DIR/projects` or `~/.claude/projects`; `<sid>` must match `[A-Za-z0-9_-]+`.
- **Rationale**: a subagent's shell sees only the parent's session id (verified: this very
  pipeline's subagents carry `CLAUDE_CODE_SESSION_ID` = the parent's and `CLAUDE_CODE_CHILD_SESSION=1`),
  so the id narrows the search to one session and the verify call names the context.
- **Alternatives**: `nudge.remember_session`'s `last-session.json` (the last session, not the
  attempt's); the encoded-cwd directory (a session started in one directory works in another:
  this operator session started in the carbon checkout and runs dkify in this worktree).

## R-02 — How are usage lines summed?

- **Decision**: one usage per `message.id`, the last line written for it (AD-3). Buckets are
  integers only when every counted message carries them as integers ≥ 0 (a bool is not one).
- **Rationale**: the brief measured a 2.0–2.9× over-count from per-line sums.
- **Alternatives**: per `requestId` (equivalent on the inspected files, but `message.id` is what
  the usage belongs to).

## R-03 — Sidechain lines

- **Decision**: scope is the file. Every line of a subagent file counts; in a main file
  `isSidechain` lines are skipped (AD-4).
- **Alternatives**: 3.0's global sidechain skip (would zero every worker attempt).

## R-04 — Compactions and re-reads

- **Decision**: `system` lines with subtype `compact_boundary` inside the window, validated as 3.0's
  `_boundaries` does (trigger `auto|manual`, `preTokens`/`postTokens` non-negative ints, a
  timezone-aware `timestamp`), without its sidechain skip. `rereads_after` =
  `len(files_read(before) & files_read(after))` within the window, where a file read is a `Read`
  tool naming a file or a shell read as dkify#537 classifies it.
- **Port source**: dkify#537 head `2a80cc75` (`src/dkify/agents/shell_reads.py`, 375 lines, and
  `tests/test_shell_reads.py`); `files_read` from dkify#531/#537's `agents/runtime.py`. Read with
  `git show 2a80cc75:<path>` (the object is in this repository's store). The port lives once, in
  `scripts/run_usage/shell_reads.py`, with #537's test table vendored as parity vectors.
- **Alternatives**: a fresh parser (a second definition of "a file read": `[NODUP]`).

## R-05 — The `dk.run.v3` schema source

- **Decision**: vendor `schemas/dk.run.v3.json` byte for byte from commit `058858bb` (the 017
  branch; verified sha256 `27421396688d0a532d1b7a00ed3d7cc8f0b9b22e7624846a8b673dfa8383467d`),
  the same bytes dkify-ops vendored. Re-pin to the `release/3.0` merge commit when X-A lands.
- **Verified**: `git ls-tree origin/release/3.0 schemas/` has no `dk.run.v3.json`; no 017 PR is
  open against `release/3.0` (2026-10-06).
- **Keywords the schema uses**: `$schema`, `$id`, `title`, `description` (annotations),
  `type` (incl. type lists), `additionalProperties: false`, `properties`, `required`, `const`,
  `enum`, `minLength`, `maxLength`, `minimum`, `pattern`, `format: date-time`, `items`.

## R-06 — Validating with the standard library

- **Decision**: `scripts/run_usage/schema_check.py`, a subset validator for exactly the keywords
  in R-05, that **raises on any keyword it does not implement** (annotations excepted), returns the
  first failing JSON pointer, and treats `bool` as not an integer. `format: date-time` is RFC 3339
  with a required offset (`Z` or `±HH:MM`).
- **Alternatives**: the `jsonschema` package (a new dependency; AGENTS.md: stdlib only).

## R-07 — The run-sync hand-off

- **Decision**: as agreed with dk-os 014 S5 and written in `contracts/run-usage-export.md`:
  NDJSON on stdout (or `--out`), diagnostics on stderr, ids `null`, replay marked by location
  and binding.
- **Alternatives**: a dkify-owned spool file (drafted first, dropped: dkify-ops already reads a
  file, a directory or stdin, and a spool would be a second hand-off format).

## R-08 — The pinned Context Mode package (verified from the tarball)

`npm pack context-mode@1.0.169 --cache <scratch> --ignore-scripts` into the scratchpad; the
tarball's integrity is `sha512-94JIaFuL…FkVnQ==`, equal to the pin. Read from the unpacked
package (it is never copied into this repository):

| Fact | Where | Used by |
|---|---|---|
| `hooks/hooks.json` has **14 commands over six events**: `PostToolUse` 1, `PreCompact` 1, `PreToolUse` 9 (`Bash`, `WebFetch`, `Read`, `Grep`, `Agent`, `…ctx_execute`, `…ctx_execute_file`, `…ctx_batch_execute`, `mcp__`), `UserPromptSubmit` 1, `SessionStart` 1, `Stop` 1; every command is `node "${CLAUDE_PLUGIN_ROOT}/hooks/<name>.mjs"` | hooks.json | P-4, the wiring's hook-set check |
| The hooks find the server through `hooks/core/mcp-ready.mjs` `sentinelDir()`: `CONTEXT_MODE_MCP_SENTINEL_DIR` when set, else `/tmp`. A marker is a file named `context-mode-mcp-ready-<pid>` whose content `parseInt`s to a pid; it counts as live when `kill(pid, 0)` succeeds (or EPERM), or when its mtime is under 90 s old | mcp-ready.mjs | R1 = A |
| `mcp-ready.mjs` is imported only by `hooks/core/routing.mjs` (`mcpRedirect`), so the override governs every readiness check the hooks make | grep | R1 = A |
| The server writes `/tmp/context-mode-mcp-ready-${process.pid}` (hard-coded `"/tmp"` on Unix in `server.bundle.mjs`) and never reads `CONTEXT_MODE_MCP_SENTINEL_DIR` (0 occurrences) | server.bundle.mjs | R1 = A: the wrapper writes our own marker |
| The `Agent` branch of `routePreToolUse` returns `modify` (appends routing text to the subagent prompt) **without** the readiness guard | routing.mjs:892 | P-8 (health probe before launch) |
| `ctx_execute {language, code}`, `ctx_execute_file {path, language, code}`, `ctx_batch_execute {commands: [{label, command}]}` | build/server.js | FR-022 guard parity |
| `package.json` `scripts.postinstall = node scripts/postinstall.mjs`; dependencies `@clack/prompts`, `@mixmark-io/domino`, `@modelcontextprotocol/sdk`, `better-sqlite3`, `picocolors`, `turndown`, `turndown-plugin-gfm`, `zod` | package.json | P-2 |
| `hooks/ensure-deps.mjs` runs `npm install` / `npm rebuild better-sqlite3` from a hook when the native binding is missing or on another ABI | ensure-deps.mjs | `check` refuses a node/ABI mismatch before launch, so this never runs from our sessions |
| `hooks/heal-partial-install.mjs` resolves the Claude config dir from `CLAUDE_CONFIG_DIR`, else `~/.claude` | heal-partial-install.mjs | P-4's prefix covers it |

**R1 = A consequence (recorded, not a blocker)**: the server refreshes the mtime of its own `/tmp`
marker only. Our per-session marker is written once by the wrapper, so after the server dies the
hooks treat it as live for at most 90 s from when it was written, and then delete it. The
two-session test (scenario 19) checks the steady state, after that window.

**Alternatives**: R1-B (patch the bundle) is the fallback the decision names, only if the live
two-session test disproves A.

## R-09 — Reusing the saved T025 lock

- **Decision**: `scripts/context_mode/package.json` and `package-lock.json` come from the saved
  patch `T025-context-mode-lock.patch` (sha256 `79a9f2ec…c226d8`, from 017's interrupted T025),
  whose lock is lockfileVersion 3 with 140 packages, each with a registry sha512 integrity, and
  `context-mode`'s equal to the pin. Only the description text changes (it named a 3.0 command).
  Its seven lock tests are the starting point of the P-1/P-2 tests.
- **Alternatives**: resolving a fresh lock (network, and a different set of transitive versions
  from the one verified on 2026-10-05).

## R-10 — The gate CPU budget the harness waits on

- **Decision**: the harness imports `dkify.budget` and uses `budget.size(cfg)` as its load
  budget. `dkify.budget` exists only with dkify#607 (DKOSPLAT-101 on main); without it the
  harness refuses to run, naming #607. No load number of its own, no stacking: when #607 merges,
  the harness works unchanged.
- **Verified**: `origin/fix/dkosplat-101-gate-cpu-budget-main` `697b1596`, `src/dkify/budget.py`:
  `size(cfg) -> int` = `[gates] budget` when a positive int, else half the cores.
- **Alternatives**: stacking this PR on #607 (couples two reviews for one import); a local
  half-the-cores constant (a second budget: `[NODUP]`).

## R-11 — Process-group termination and cleanup in the harness

- **Decision**: reuse `dkify.swarm._shell` (new session, `killpg` on timeout) and
  `swarm.setup_commands` / `swarm.run_setup` for worktree setup; the harness's own leftover check
  lists worktrees, the run's process group and per-run directories. When DKOSPLAT-102/-103 land on
  main (#609, #610 — #610 being restructured so the reaper leaves core), the harness moves to their
  helpers in that PR.

## R-12 — Where the opt-in's runtime lives

- **Decision**: `<dk_home()>/runtimes/context-mode-1.0.169-<ABI>/`, built in a generation
  directory and swapped in with `os.replace`; the marker beside it. `dk_home()` honours
  `DKIFY_HOME`, so tests never touch `~/.dk`.
- **Note**: this operator's runs use a private `DKIFY_HOME` inside the worktree's gitignored
  `.venv`, so a live bootstrap here never writes `~/.dk`.

## R-13 — Which Claude Code flags carry the per-session wiring

- **Decision**: `claude --session-id <uuid> --mcp-config <state>/mcp.json --settings
  <state>/settings.json` (interactive, R2 = C); the replay adds `-p`, `--output-format json`,
  `--setting-sources project,local`, `--strict-mcp-config`, `--disallowedTools …ctx_upgrade`,
  `--model`, `--dangerously-skip-permissions`, stdin `/dev/null`. A variadic flag is always
  followed by another option, never by the prompt.
- **Verified**: the flags exist on 2.1.291 (`claude --help`); the interactive combination is A-4.

## R-14 — Context Mode's hooks run npm unless better-sqlite3 is nested

- **Finding**: every hook imports `hooks/ensure-deps.mjs`, which at import runs `ensureDeps()`.
  For `better-sqlite3` it checks `existsSync(resolve(root, "node_modules", pkg))` with `root` the
  package dir (`.../node_modules/context-mode`), the plugin-cache layout. When absent it runs
  `npm install better-sqlite3 --no-package-lock --no-save --silent` (cwd = package dir, timeout
  120 s); when present it checks `build/Release/better_sqlite3.node` and otherwise runs a heal
  path. Our `npm ci` hoists the dependency to `<runtime>/node_modules/better-sqlite3`, so the
  check missed.
- **Evidence** (T024, 2026-10-06): during one Haiku session five `npm install better-sqlite3`
  runs chained at the 120 s timeout, all ECONNREFUSED through the closed proxy, and npm wrote
  `~/.npm/_logs` and cache index entries.
- **Decision** (R1 = A holds, no package change): bootstrap links
  `context-mode/node_modules/better-sqlite3` to `../../better-sqlite3` and checks the binary
  through the link; `pinned_internals` also fails if `ensure-deps.mjs` stops containing the
  lookup text. Defence in depth: the hook prefix and the server env carry
  `npm_config_cache=<state>/npm-cache`, `npm_config_offline=true`,
  `npm_config_update_notifier=false`, so an npm spawned anyway cannot reach the network or write
  `~/.npm` and fails fast. Claude's own environment does not get them.
