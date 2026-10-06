# Research — 017-run-v3-context-mode

Phase 0 of `/dk-plan`. The brief (`briefs/00-run-v3-context-mode-opt-in.md`) already settles the
technology: this is a change inside an existing Python CLI, so every "unknown" is a question about
the code it extends, not about which library to pick. Each was answered by reading the tree at
`5b3dd094` (DKOSPLAT-83…86 merged in), and re-checked at `bd264360` after #492 and #531/#537
(DKOSPLAT-87) were merged in. Line numbers below are from that tree; the brief's are from
`d61991a` and several have moved.

> **Retarget (2026-10-06, D044).** R-1 to R-5 stand. R-6 to R-11 answer US-4 and US-5 questions,
> which are out of scope here (US-4 moot on 3.0; US-5 moved to the 3.6 feature); they are kept as
> that feature's design input. Verified for the Retarget against dkify `origin/main` `dee5cb8c`
> (3.6.4): no headless worker, no `run_sync`, no `dk.run.*` schema, no `tool_calls` reader and no
> `compare_results`; its only run record is `runlog.py`'s `dk.task-attempt.v1` (brief "Retarget").

## R-1 — Where the Reuse-map rows actually are now

- **Decision**: Build on the rows as the brief names them, at these verified locations.
- **Rationale**: A-4 says the 83…86 symbols are read from the code, not the brief.

| Row | Brief said | In this tree | Note |
|---|---|---|---|
| 1 | `claude.py:550-569` `parse_envelope` | `src/dkify/agents/claude.py:711-740` (was :606 before #531/#537 merged) | 86's disjoint rule is applied to `usage` only; `_models_by_use(data.get("modelUsage"))` (85) already walks `modelUsage` for model ids |
| 2 | `runtime.py:163-182` `Envelope` | `src/dkify/agents/runtime.py:163-183` | `thinking_tokens` present |
| 3 | `schema.py:58-67` `TokenUsage` | `src/dkify/ledger/schema.py:60-78`; `output_tokens()` at :80 | `total` sums three keys |
| 5 | `invoke.py:437-446` | `src/dkify/runtime/invoke.py:439-442` | `_await_agent` at :367 |
| 6/7 | `run_sync.py:52-96`, `:173-207` | same (`_WIRE` :52, `run_projection_schema` :60, `project_sync_run` :173) | `tokens` is copied whole at :187 — the defect row 6 fixes |
| 12 | `claude.py:483-548` `transcript_probe` | `transcript_probe` at `claude.py:539`; **DKOSPLAT-87 (#531/#537)**: `_projects_dir()` at `:607`, `tool_calls(record, project_root) -> ToolLog` at `:613`; `ToolCall`/`ToolLog`/`Unmeasured` at `agents/runtime.py:205-248`; `score_run` at `tags/budgets.py:224` (`files_read` computed inline at :278-286) | `rereads_after` is computed from `tool_calls`, and the transcript fallback is its session-id lookup (R-4). No `tool_use` parser and no cwd-munging helper is written here |
| 13 | `claude.py:461-476` | `headless_invoke` at `claude.py:495-532` | 83's `--setting-sources`, `--mcp-config`, `--strict-mcp-config`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY` present |
| 16 | `base.py:339-361` | `supports` at `src/dkify/agents/base.py:339` | |
| 16 | `agents_cli.py:100,170,181` | `:100`, `:173`, `:184` | |
| 19 | `liveness.py:79-100` | `acquire` at `src/dkify/pipeline/liveness.py:77` | `_ACQUIRE_WAIT_S = 0.2` at :74 |
| 24 | `spans.py:131-161` | `_root_attributes` at :131; tokens at :153-154 | 86's `output_tokens` already in |
| 25 | `auto.py:1207-1213` | unchanged | |
| 26 | `worker.py:527-530` | `:527-528` | |
| 27 | `implement.py:1330-1339` | identity check at `:1290` and `:1338` | L001 trap confirmed |

- **Alternatives considered**: none; the map is binding (`[NODUP]`).

## R-2 — `modelUsage` summing vs DKOSPLAT-86's `usage` rule

- **Decision**: `parse_envelope` sums `modelUsage[*].{inputTokens, outputTokens,
  cacheReadInputTokens, cacheCreationInputTokens, thinkingTokens}` when **every** entry carries
  `type(x) is int` for the four required keys; `thinkingTokens` per entry is applied with 86's
  disjoint rule (`0 <= thinking <= output`), and if any entry's thinking is unsplittable the
  run's thinking is `None` and completion keeps that entry's output whole. Otherwise fall back to
  `usage` (`input_tokens`, `output_tokens`, `cache_read_input_tokens`,
  `cache_creation_input_tokens`, `output_tokens_details.thinking_tokens`). The source goes on
  `Envelope.usage_source` and then `result.usage_source`.
- **Rationale**: `usage` omits secondary-model calls (verified: 85's sonnet-webfetch fixture). The
  disjoint rule stays 86's — a private per-entry helper reuses the same predicate.
- **Alternatives considered**: (a) keep `usage` and add cache fields only — leaves Haiku's 189/41
  out, and SC-001's reconciliation fails; (b) a partial sum over the entries that are well-formed —
  would mix sources silently, against `[LOUD]`.
- **Open coordination**: brief "Merge order" step 2 — raise on #526 (86) that `usage` omits
  secondary calls. If 86 adopts the sum before PR-B, row 1 shrinks to the cache fields.

## R-3 — How v1/v2 bytes stay identical

- **Decision**: In `project_sync_run`, after the property copy, rebuild `tokens`:
  `v1/v2 → {k: tokens[k] for k in ("prompt","completion","thinking") if k in tokens}`;
  `v3 → {k: tokens.get(k) for k in the five keys}`. The byte-identity test (RFC 8785
  `canonical_bytes`) is written first and red.
- **Rationale**: Today's v2 bytes carry exactly the keys present (a record without `thinking`
  projects without it). "Present" rather than "all three" is what keeps them identical.
- **Alternatives considered**: strip the cache keys in `TokenUsage.to_dict` — breaks the ledger
  record and the v3 projection; a separate v2 projector — a sibling of `project_sync_run`
  (`[NODUP]`).

## R-4 — Reading compactions from a Claude transcript

- **Decision**: One pass over the session JSONL. A line with `type == "system"`,
  `subtype == "compact_boundary"` and a timezone-aware `timestamp >= run.started_at` is a completed
  compaction; `compactMetadata.{trigger, preTokens, postTokens}` give `trigger`,
  `tokens_before`, `tokens_after` (each type-checked; a bad value becomes `null`, a bad trigger
  drops the line with a note). That pass reads `system` lines only. It never parses `tool_use`.
- **`rereads_after` (amendment X-2, re-sourced 2026-10-05, brief commit `bd264360`)**: from
  DKOSPLAT-87's reader, never a second one. For boundary *i* at time *Bᵢ* (its line's
  `timestamp`): `before = files_read(integration.tool_calls({**record, "ended_at": Bᵢ}, root))`,
  `after = files_read(integration.tool_calls({**record, "started_at": Bᵢ}, root))`,
  `rereads_after = |before ∩ after|`. `files_read(log)` is the one helper beside `ToolLog`
  (`agents/runtime.py`) that `score_run` is refactored onto, with its behaviour unchanged: every
  `ToolCall.read` path, `shell_reads` path and `shell_partial` path. Both windows are the
  reader's own: closed `[started_at, ended_at]`, main conversation only, each `tool_use` id once.
  `Unmeasured` gives `None` for every entry. Cost: two log passes per compaction, and runs
  compact a handful of times at most.
- **Transcript path**: the hook payload's `transcript_path` when any event carries one, else
  `ClaudeIntegration.session_logs(session_token)`, the lookup factored out of
  `tool_calls` (`_projects_dir().glob("*/<session>.jsonl")`). It finds a task worktree's log as
  well, which a cwd-munged path would miss. `transcript_probe` and its cwd munging stay as they
  are (`[NODUP]`: one lookup by session id, shared, never copied).
- **Attempts**: the count of `PreCompact` events in `compaction-events.jsonl`. Completed is
  `len(compactions)`. Source is `transcript` or `hooks`.
- **Hooks-only**: each `SessionStart` event with `source == "compact"` pairs with the latest
  preceding `PreCompact`'s `trigger`; `at` is the SessionStart's own `at`; token counts and
  `rereads_after` are `null`.
- **Rationale**: A-2 (verified on 2.1.289). Session ids are per run except on `--resume`, which is
  why the `started_at` filter exists (Acceptance 8).
- **Alternatives considered**: counting PreCompact events as compactions — bailed attempts would
  count (the planted violation of Verification 3).

## R-5 — The recorder hook

- **Decision**: `HOOK_SCRIPT` is an inline Python body run as
  `<shlex.quote(sys.executable)> -c <shlex.quote(HOOK_SCRIPT)> <shlex.quote(events_path)>`. It reads
  the hook JSON from stdin, keeps `hook_event_name`, `trigger` or `source`, `session_id`,
  `transcript_path`, adds `at = datetime.now(timezone.utc).isoformat()`, writes one line with
  `os.open(path, O_WRONLY|O_APPEND|O_CREAT)`, and wraps everything in `try/except BaseException:
  pass` followed by `sys.exit(0)`.
- **Rationale**: FR-009 — no dkify import (the interpreter may be a different venv in a target
  repo), never block a compaction, `custom_instructions` dropped at the source.
- **Alternatives considered**: a script file under the run dir — one more prewrite and one more
  path to quote, for no gain; `dkify` CLI as the hook — fails when dkify is not importable.

## R-6 — Context Mode runtime layout and bootstrap — out of scope (US-4; design input for the 3.6 feature)

- **Decision**: `src/dkify/agents/context_mode.py` mirrors `dkd_runtime.py`: `runtime_dir()` →
  `~/.dk/runtimes/context-mode-1.0.169-<ABI>/`, `MARKER` reused from `dkd_runtime`,
  `identity()`, `_ready()`, `ensure(*, bootstrap, force)` with `.context-mode.lock` and an atomic
  generation directory. Bootstrap commands, in order:
  1. copy `package.json` and `package-lock.json` (package data) into the generation dir;
  2. `npm ci --ignore-scripts --no-audit --no-fund`;
  3. `npm rebuild better-sqlite3 --ignore-scripts=false`;
  4. `node -e "new (require('better-sqlite3'))(':memory:').close()"`;
  5. the proxy probe: `NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9 node -e "fetch('https://registry.npmjs.org/').then(()=>process.exit(1),()=>process.exit(0))"` — exit 0 means the request failed through the black hole;
  6. write the marker `{version, lock_sha256, node_path, node_version, abi, platform}`.
  The node used is `shutil.which("node")` resolved to an absolute path, recorded in the marker
  and used for every later spawn.
- **Rationale**: P-1/P-2; the dkd layout already solves concurrency and partial installs.
  The npm registry is reached only by the user's explicit bootstrap, never at run time.
- **Alternatives considered**: shipping the package in the wheel — ELv2 in an MIT wheel; `npx` —
  unpinned and reaches the registry per run.
- **Where the lock file comes from**: generated once, by hand, with
  `npm install --package-lock-only --ignore-scripts context-mode@1.0.169` in a scratch dir; the
  test (P-1) pins the version and the integrity digest. Regenerating it is its own PR.

## R-7 — Where Context Mode decisions are made — out of scope (US-4; design input for the 3.6 feature)

- **Decision**: `build()` resolves `context_mode: bool | None`:
  `None` → `read_config(...)["claude"]["context_mode"]`; then if `run_context` carries
  `execution`, an explicit `True` raises `UnsupportedInvocation`, and a config `True` becomes
  `False` with `run.result["context_mode_off"] = {"reason": "dispatched-execution"}` (the
  transcript event `context_mode_off` is written at `_execute_headless`'s `run_start`). The
  resolved value goes on `InvocationSpec.context_mode`. `supports()` refuses it for adapters
  without `Capabilities.context_mode`. For Claude, `build()` then calls
  `context_mode.preflight(project_root)` — runtime ready, marker ↔ current node, proxy probe
  cached in the marker, `permissions.ask` check — before `headless_invoke`, so a refusal precedes
  any agent start.
- **Rationale**: FR-024 says a code mechanism; `build()` is the one door every headless path
  (local, worker, execution serve) goes through.
- **Run dir**: `InvocationSpec` has no run dir, but `spec.result_path` is
  `Ledger.result_path(run_id)` = `<run>/result.json`, so `headless_invoke` uses
  `spec.result_path.parent`. No new spec field.

## R-8 — Machine-wide serialization — out of scope (US-4; design input for the 3.6 feature)

- **Decision**: `liveness.acquire(..., wait_s: float = _ACQUIRE_WAIT_S)` keeps the 0.02 s poll for
  the first 0.2 s, then backs off doubling to 1 s. `_execute_headless` wraps `_await_agent` in
  `acquire(Path("/tmp"), run.run_id, "dkify-context-mode.lock", wait_s=spec.timeout_s)` when
  `spec.context_mode`. Before blocking it does one non-blocking try; on contention it reads the
  owner and writes `context_mode_wait` (holder run id and pid), then waits. `RunIsLive` after
  `wait_s` closes the run as `timeout` with `result.timeout = {"reason": "context-mode-lock",
  "limit_s": spec.timeout_s}` and the FR-031 fields. `PermissionError` opening the lock file is a
  refusal (`model_error` with the path), never a skip.
- **Rationale**: the wall timeout starts inside `agent_process.run`, so waiting outside it does not
  consume it (P-8). The kernel releases `flock` on SIGKILL.
- **Alternatives considered**: a lock per project — Context Mode's `/tmp` marker is machine-wide.
- **Open**: A-8 (stale `/tmp` "server running" marker after SIGKILL) — decided by live step 6.

## R-9 — Proof of load — out of scope (US-4; design input for the 3.6 feature)

- **Decision**: After the agent exits, `loaded = any((run_dir / "cm").rglob("*"))` restricted to
  regular files; the live test pins the exact file name the server creates, and the check is
  narrowed to it then. `extensions = [{"name": "context-mode", "version": "1.0.169",
  "patch_sha": None}]` only when loaded.
- **Rationale**: P-9; a requested-but-dead server must not be stamped.

## R-10 — Replay outcome, cost and retries — out of scope (US-5; design input for the 3.6 feature)

- **Decision**: `TaskOutcome.status` ∈ {done, gate_failed, gate_unavailable, failed, skipped,
  deferred, dependency_unmet}; `failed` carries `cause` (model_error, timeout, no_result, …). Map:
  `done` + approved review → `pass`; `done` + findings → `partial`; `gate_failed`, a
  rejected-empty `done` (the engine's `rejected`), or a rejected review → `fail`; `failed` with
  cause ∈ {model_error, timeout, no_result, stuck_loop} → `error`; `gate_unavailable`, `failed`
  with cause ∈ {config_error, auth_error}, a checkout failure, `skipped`, `deferred` or
  `dependency_unmet` → `unrunnable`. `retries = len(prior_run_ids)`. `cost_usd` = Σ
  `cost_actual_usd` over `run_id` and `prior_run_ids` from the worktree ledger (a null counts as
  `usd_per_run` for SPEND, but the matrix cell keeps the real Σ only when every value is known —
  otherwise it is `None`, which `compare_results` reports as `unknown_metrics`). `latency_s` =
  wall time of `implement_task`.
- **Rationale**: Brief "Pilot harness" table; `compare_results` requires numeric `retries`.
  `skipped`/`deferred`/`dependency_unmet` are not in the brief's table; they cannot be judged, so
  they are `unrunnable` (recorded as an implementation-time interpretation, not a new rule).

## R-11 — Peak per-call context (pilot metric only) — out of scope (US-5; design input for the 3.6 feature)

- **Decision**: from the arm's transcript, `max` over `assistant` lines of
  `message.usage.input_tokens + cache_read_input_tokens + cache_creation_input_tokens`. Harness
  only, never on the record (A-9).
