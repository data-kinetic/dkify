# Task Breakdown — 017-run-v3-context-mode

**Branch**: `feat/dkdevops-418-context-mode-pilot` (line `release/3.0`)
**Spec**: [`spec.md`](spec.md)
**Plan**: [`plan.md`](plan.md) · **Brief (binding)**: [`briefs/00-run-v3-context-mode-opt-in.md`](../../../briefs/00-run-v3-context-mode-opt-in.md)
**Ticket**: Plane DKDEVOPS-418

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [kind:?] [intent:change|verify] Description — `file/path.ext`
```

- `[P]`: parallelizable (different files, no unmet dependency)
- `[needs:…]`: declared ordering; `dkify graph` reads it with the backtick paths
- `[docs]`: documentation-only row
- `[intent:verify]`: may leave inspected files unchanged, must return durable evidence
- Each row names its plan component (`B7`, `C9`, …) and the FRs it satisfies.
- Delivery slices (FR-040): **PR-A** contract → **PR-B** record (Phases 1–5) → **PR-C** opt-in
  (Phase 6) → **PR-D** pilot (Phase 7) → **PR-E** 3.5 (Phase 8). Phase boundaries are PR
  boundaries; do not mix rows of two PRs in one commit.
- **Every row lands through the `.dk/gates.yaml` `pytest` gate** (the whole suite, `must_exit: 0`),
  and a row that fails it is rolled back. So no row commits a failing test or a planted
  violation. A red-first test is committed as `xfail(strict=True)`, with its red run quoted. The
  row that turns it green removes the marker in the same commit, because a strict XPASS fails the
  gate. A planted violation is an uncommitted mutation: run the test, quote the failing output in
  `verification/gateneg.md`, revert, then let the gate run (FR-041 shows the block; it does not
  commit it).

## Phase 1 — Setup (PR-B)

*Branch hygiene and test scaffolding. Nothing here changes behaviour.*

- [x] T001 [intent:verify] [kind:setup] B0 — confirm the `498e736736` secret-scan fix is on this branch (content of both files equals `498e736736`'s; it is, as `0c9e6ed3`); if a rebase drops it, re-cherry-pick without `-x` as the first PR-B commit. Evidence: `git diff 498e736736 HEAD -- _research/unify/` empty — `_research/unify/DK-OS-v3.json`, `_research/unify/DK-OS-v3.md`
- [x] T002 [P] [kind:setup] B14 — the `live` marker description gains `DK_CLAUDE_LIVE=1` + `claude`/`node` on PATH; add a `tests/conftest.py` skip helper keyed on it (FR-041 support, plan Testing strategy) — `pyproject.toml`, `tests/conftest.py`
- [x] T003 [P] [kind:test] Hermetic compaction fixtures. Static files: transcripts with 0/1/2 completed `compact_boundary` lines and a pre-run boundary (no `tool_use` lines; the compaction reader never parses them), an unreadable transcript, and hook-event JSONL with valid, malformed, bool-as-int, naive-timestamp and space-in-path lines. Session logs that carry tool calls are not hand-written here. `[NODUP]`: hoist DKOSPLAT-87's builder (`_claude_log`, `_read`, `SESSION`, `CONTENT`, `IN_RUN`) out of `tests/test_tags.py` into `tests/claude_log_fixtures.py` unchanged. Add a `compact_boundary(at, trigger, pre, post)` line builder and an `extra` argument for raw lines, then make `tests/test_tags.py` import them. Its tests pass unmodified (FR-010…FR-014, contracts/compaction-events.md) — `tests/claude_log_fixtures.py`, `tests/test_tags.py`, `tests/fixtures/compaction/README.md`, `tests/fixtures/compaction/transcript-two-boundaries.jsonl`, `tests/fixtures/compaction/transcript-no-boundary.jsonl`, `tests/fixtures/compaction/transcript-pre-run-boundary.jsonl`, `tests/fixtures/compaction/hook-events.jsonl`, `tests/fixtures/compaction/hook-events-malformed.jsonl`

## Phase 2 — Foundational: record fields and byte identity (PR-B)

*Blocking for US-1, US-2 and US-3. The byte-identity test is written first and its red state is
proven and quoted, not committed (FR-016). Order: T004 → T007 → T006. The rebuild lands before
the fields. A `TokenUsage` with cache keys makes every `Run`-based v1/v2 projection raise
`run.tokens.cache_read: not permitted`, so T006 cannot pass the gate before T007.*

- [x] T004 [kind:test] [needs:T001] B1 — byte-identity test, **red first**: a record carrying every new field (`cache_read`, `cache_write`, `compactions`, `extensions`, `agent_profile`, `usage_source`), built as a mapping so it exists before T006, vs. the same record stripped projects RFC 8785–equal through v1, v2, `scrub_run` and the worker's hosted `run`, one parametrized case per surface. Run it on the unchanged tree and quote the output in `verification/gateneg.md`. Expected: v1/v2 raise `not permitted`, the worker raises at `TokenUsage(**…)`, and `scrub_run` is already green. The observed run decides. Commit every case seen red as `xfail(strict=True, reason="FR-016 red first; green at T007/T006")` and a case already green unmarked, so the gate passes (FR-016) — `tests/test_run_sync.py`, `tests/test_execution_worker.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [x] T005 [P] [needs:T001] B2 — `Envelope` gains `cache_read_tokens`, `cache_write_tokens`, `usage_source` (all default `None`) (FR-001, FR-002) — `src/dkify/agents/runtime.py`, `tests/test_agent_runtime.py`
- [x] T006 [needs:T007] B3 — `TokenUsage` gains `cache_read`/`cache_write` (int | None) and a derived `context_size` property, never stored (FR-005); `Run` gains `compactions` (list | None), `extensions` (list, default `[]`), `agent_profile` (None) (FR-021); regenerate `schemas/dk.run.v1.json` additively (FR-018); remove the `xfail` marker from every T004 case this turns green, expected to be the worker's hosted `run` — `src/dkify/ledger/schema.py`, `schemas/dk.run.v1.json`, `tests/test_schemas.py`, `tests/test_execution_worker.py`
- [x] T007 [needs:T004] B4 — rebuild `tokens` per projection version inside `project_sync_run`: v1/v2 keep only the keys present among `prompt`/`completion`/`thinking`. The rebuild is a no-op on today's records. T004's v1/v2 cases go green and their `xfail` markers come off in this commit. Planted violation, uncommitted: revert the rebuild, show v2 fails, quote both runs, then restore (FR-016, FR-041) — `src/dkify/run_sync.py`, `tests/test_run_sync.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [x] T008 [P] [needs:T006] B11 — telemetry v1 regression: the whitelist test on a real run record carrying every new field still scrubs to v1 bytes; no path, count of paths or extension detail leaks (`[PRIVY]`/`[NOLOG]`, FR-016) — `tests/test_telemetry_projection.py`

## Phase 3 — US-1 Honest input accounting (P1, PR-B)

*Acceptance 1–4. Independently testable on the DKOSPLAT-85/-86 envelope fixtures.*

- [x] T009 [US1] [needs:T005] B7 — `parse_envelope` sums `modelUsage` over every model when every entry is integer-complete (bool rejected), applying 86's thinking-disjoint rule per model through one shared helper, which is DKOSPLAT-86's inline split factored out of `parse_envelope` (not a second copy) and also used by the `usage` fallback, else falls back to `usage`; sets `usage_source`; unreadable counts are `None`, never 0; Σ cost within ±1e-9 (FR-001…FR-003) — `src/dkify/agents/claude.py`, `tests/test_claude_usage_accounting.py`, `tests/test_claude_thinking_tokens.py`
- [x] T010 [US1] [needs:T006,T009] B10 (accounting half) — `_await_agent` copies the five counts into `run.tokens`, `result.usage_source`, and `result.usage_basis = "session-cumulative"` only for a resumed run; a non-Claude agent's envelope leaves `cache_read`/`cache_write` null and its other counts byte-for-byte unchanged (US-1 edge case) (FR-001, FR-002, FR-004) — `src/dkify/runtime/invoke.py`, `tests/test_claude_usage_accounting.py`
- [x] T011 [P] [US1] [needs:T006] B12 — OTLP run span: `gen_ai.usage.input_tokens` cache-inclusive, plus `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.cache_creation.input_tokens`, `dk.compactions.count`, `dk.extensions`; absent values omitted; the span contract's attribute table updated and states the sink is dormant (FR-007) — `src/dkify/telemetry/spans.py`, `tests/test_telemetry_spans.py`, `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md`
- [x] T012 [P] [US1] [needs:T006] B13 — dk-auto parent rollup sums all five counts under the existing `None → 0` rule; parent `compactions = None`; `extensions` is the ordered union of the children's (FR-006) — `src/dkify/pipeline/auto.py`, `tests/test_auto_pipeline.py`

## Phase 4 — US-2 Compactions on the record (P1, PR-B)

*Acceptance 5–8b. The recorder is stdlib-only and never enters a scaffolded settings file.*

- [x] T013 [US2] [needs:T009,T003] [kind:refactor] `[NODUP]` B17: reuse DKOSPLAT-87's session-log lookup, never a second one. Factor `ClaudeIntegration.tool_calls`' lookup (the session-id check, `_projects_dir().glob("*/<session>.jsonl")` and its two `Unmeasured` reasons) into `ClaudeIntegration.session_logs(session) -> list[Path]`, which `tool_calls` then calls. Behaviour is unchanged: the `tests/test_tags.py` session-log tests pass unmodified. Add one test that `session_logs` returns exactly the logs `tool_calls` reads, in the worktree-cwd and moved-`CLAUDE_CONFIG_DIR` cases. It is the compaction reader's transcript fallback (T017). `transcript_probe` and its cwd munging stay untouched, and no munging helper is added (plan Constitution Check) — `src/dkify/agents/claude.py`, `tests/test_tags.py`
- [x] T042 [US2] [needs:T013] [kind:refactor] `[NODUP]` B18, X-2: one "files read" set for both consumers. Add `files_read(log: ToolLog) -> frozenset[str]` beside `ToolLog`: every `ToolCall.read` path, every `shell_reads` path and every `shell_partial` path, spans dropped. Refactor `score_run` to compute `EfficiencyScore.files_read` as `len(files_read(log))`, behaviour unchanged (DKOSPLAT-87's score tests pass unmodified). A new test asserts `score_run(...).files_read == len(files_read(log))` on a log that mixes `Read`, `cat`, `sed -n`, `cat f | grep x`, `Grep`, `Glob` and `Edit`, and that the helper holds exactly the read and shell paths. Planted violation, uncommitted: an inline set in `score_run` that drops `shell_partial` fails the equality test. Quote the output, then revert (FR-012, FR-041) — `src/dkify/agents/runtime.py`, `src/dkify/tags/budgets.py`, `tests/test_tags.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [x] T014 [P] [US2] [needs:T003] B8 (recorder) — `runtime/compaction.py`: `HOOK_SCRIPT` (stdlib only, always exits 0 even on garbage stdin, keeps event/trigger-or-source/session id/transcript path/own timestamp, drops `custom_instructions`) and `settings_fragment(events_path)` for `PreCompact`/`PostCompact`/`SessionStart:compact` with every command and path quoted to survive spaces (FR-008, FR-009, FR-014) — `src/dkify/runtime/compaction.py`, `tests/test_compaction_capture.py`
- [x] T015 [US2] [needs:T013,T014,T042] B8 (reader). (a) `read_compactions(events_path, transcript_paths, started_at)` returns completed boundaries at or after the run start. They come from the transcript (the hook payload's `transcript_path` when an event carries one, else `transcript_paths`), and from hook events otherwise. Attempts and completions are counted separately, with their source, under the summary. The validated parser drops a malformed line with a line-number note. It reads `system`/`compact_boundary` lines only. (b) `count_rereads(integration, record, project_root, boundaries)` (amendment X-2): for a boundary at time B, take `files_read(integration.tool_calls({**record, "ended_at": B}, project_root))` ∩ `files_read(integration.tool_calls({**record, "started_at": B}, project_root))`, each file counted once. `Unmeasured` or `UnsupportedInvocation` gives `None` for every entry. A hooks-only entry is `None`. A readable log with no re-read is 0. This module holds no `tool_use` parser: no `_tool_paths`, no reader of `assistant` lines. Only integers leave it. Tests build session logs with `tests/claude_log_fixtures.py`: Acceptance 8a as the brief states it (before: `Read` a.py, `cat b.py`, `Grep` src/; after: `Read` a.py at another offset and once more, `sed -n '1,9p' b.py`, `Read` c.py → 2); the two-boundary case; 8b (hooks only → null; no session token → `Unmeasured` → null; no read before → 0). Planted violations, each uncommitted, its failing output quoted, then reverted: counting `PreCompact` as a compaction fails Acceptance 5; summing per-call reads instead of distinct files fails 8a (FR-010…FR-014, FR-041) — `src/dkify/runtime/compaction.py`, `tests/test_compaction_capture.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [x] T016 [US2] [needs:T014,T013] B9 — every headless Claude run writes `<run>/claude-settings.json` (run dir = `spec.result_path.parent`) via `ArgvSpec.prewrite` and passes `--settings` to it; never touches `CLAUDE_SETTINGS`, `scaffold_extras` or a project settings file; golden argv with Context Mode off (FR-008, FR-029 off-branch) — `src/dkify/agents/claude.py`, `tests/test_claude_run_model.py`, `tests/test_compaction_capture.py`
- [ ] T017 [US2] [needs:T010,T015,T016] B10 (compaction half) — `_await_agent` close, after `run.ended_at` and `run.session_token` are set: `run.compactions` + `result.compaction` summary from `read_compactions` with `integration.session_logs(run.session_token)` as the transcript fallback (an empty list when it raises `Unmeasured`); when the source is `transcript`, each entry's `rereads_after` from `count_rereads` over `run.to_dict()` and the entries' `at`, through the same reader `score_run` uses; `extensions = []`; `compactions = None` with a `compaction_capture_unavailable` transcript event when blind; `compaction_event_dropped` (line number only) per dropped line; the close never crashes on reader errors (FR-010, FR-011, FR-013, FR-014, FR-021) — `src/dkify/runtime/invoke.py`, `tests/test_compaction_capture.py`
- [ ] T018 [US2] [needs:T017,T002] B16 — live test, Context Mode off: a forced `/compact` headless run records one compaction with `rereads_after` an integer, `usage_source == "modelUsage"`, cache counts non-null; re-asserts A-2 hook semantics; skipped without `DK_CLAUDE_LIVE=1` (Verification 4) — `tests/test_context_mode_live.py`

## Phase 5 — US-3 A versioned wire (P1, PR-B)

*`dk.run.v3` is defined, generated and drift-gated; v1/v2 untouched; not pinned (`[FROZN]`).*

- [x] T019 [US3] [needs:T006] B5 — `_WIRE[3]` and `run_projection_schema(3)`: v2 + five-key `tokens`, required top-level `compactions`/`extensions`/`agent_profile`, optional `rereads_after` per entry, exactly per `contracts/dk.run.v3.md`; pre-feature records project with null cache counts, null compactions, `[]`, null profile; every v3 projection validates before it can be queued; an invalid record raises (FR-015, FR-017, FR-019) — `src/dkify/run_sync.py`, `tests/test_run_sync.py`
- [x] T020 [US3] [needs:T019] B6 — `EXPORTS["dk.run.v3"]`, generate `schemas/dk.run.v3.json`, test file == builder output; `PINNED` and the frozen files unchanged; contract fixtures still pass (FR-018, `[FROZN]`) — `src/dkify/schemas/__init__.py`, `schemas/dk.run.v3.json`, `tests/test_schemas.py`, `tests/test_frozen_contracts.py`, `tests/test_dkos_run_sync_contract.py`
- [ ] T021 [P] [US3] [docs] [intent:verify] A2 / FR-020 — PR-A: confirm the single follow-up commit `f9dcd680 docs(030): dk.run.sync.v3 carries dk.run.v3 (DKDEVOPS-418)` on `docs/030-spec-kit-v3-run` (worktree `_wt/dkify-505-contract`) touches only `contracts/dk.run.sync.v3.md`, `spec.md` FR-054, `tasks.md` T071 and US-7 scenario 1, carries the Dkify trailer, rewrites no reviewed commit; push it and post the one comment on #505. Nothing of 030 S7 is built here — `.dk/specs/017-run-v3-context-mode/contracts/dk.run.v3.md`
- [ ] T022 [docs] [needs:T018,T020,T011,T012,T008] B15 — PR-B release-ledger entry under `## 3.0.0rc4`; PR-B body quotes `git grep -n '"thinking"' -- src` with every hit classified (`[WHOLE]`) and carries the unchecked PR-E box (FR-040) — `docs/releases-3.0.md`

## Phase 6 — US-4 Context Mode as a safe opt-in (P2, PR-C)

*Rebases onto PR-B. Off by default; local headless only; refusals name `dkify agents context-mode bootstrap`.*

- [ ] T023 [P] [US4] [needs:T022] C1 — `claude.context_mode`: `Field(Bool(), default=False, doc=…)`; documented beside `claude.context_file` as "local headless runs only; forced off for dispatched executions" (FR-022) — `src/dkify/config/registry.py`, `tests/test_config_registry.py`, `docs/tech/agents.md`
- [ ] T024 [P] [US4] [needs:T022] C2 — `InvocationSpec.context_mode` (default False), `Capabilities.context_mode` (Claude `True`, all others `False`); `supports()` refuses a Context Mode spec without the capability (FR-023) — `src/dkify/agents/runtime.py`, `src/dkify/agents/base.py`, `src/dkify/agents/claude.py`, `tests/test_agent_runtime.py`
- [ ] T025 [P] [US4] [needs:T022] C4 — vendored lock: `package.json` pinning exactly `context-mode` 1.0.169 and `package-lock.json` with the brief's integrity digest; wheel includes both, never the package itself; P-1 lock test (FR-025). Check the `agents/context_mode/` data dir does not shadow the `agents/context_mode.py` module on import — `src/dkify/agents/context_mode/package.json`, `src/dkify/agents/context_mode/package-lock.json`, `pyproject.toml`, `tests/test_context_mode.py`
- [ ] T026 [P] [US4] [needs:T022] C10 — `liveness.acquire(..., wait_s=)` with back-off capped at 1 s; existing call sites unchanged; two-process `flock` test on a `tmp_path` lock file, never `/tmp/dkify-context-mode.lock`, because the gate runs `-n auto` beside other suites on a shared machine (FR-031) — `src/dkify/pipeline/liveness.py`, `tests/test_auto_pipeline.py`
- [ ] T027 [US4] [needs:T025] C5 — `agents/context_mode.py`: module constants, `runtime_dir()` under `~/.dk/runtimes/context-mode-1.0.169-<ABI>/`, `identity()`, `_ready()`, `ensure()`, the bootstrap command list (`npm ci --ignore-scripts`, one native rebuild, native probe, proxy-neutraliser probe), marker with version/lock digest/node path/node version/ABI/platform; P-2 command-list test (FR-025, FR-026) — `src/dkify/agents/context_mode.py`, `tests/test_context_mode.py`
- [ ] T028 [US4] [needs:T027] C6 — `dkify agents context-mode bootstrap [--check]` Typer sub-command; `--check` exits non-zero naming the remedy (FR-026) — `src/dkify/agents_cli.py`, `tests/test_context_mode.py`
- [ ] T029 [US4] [needs:T023,T024,T027] C3 + C7 — `build(context_mode=None)`: resolve from config; inside a dispatched execution force off with `run.result["context_mode_off"] = {"reason": "dispatched-execution"}`, refuse an explicit `True` with `UnsupportedInvocation`; preflight before any agent starts refuses a missing runtime, a marker that does not match the current Node, a failed proxy probe, or an `ask` rule in `.claude/settings.json`/`.claude/settings.local.json` (naming file and rules). Planted violation, uncommitted: removing the `execution` check fails the worker test. Quote the output, then revert (FR-024, FR-027, FR-028, FR-041) — `src/dkify/runtime/invoke.py`, `tests/test_context_mode.py`, `tests/test_execution_worker.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [ ] T030 [US4] [needs:T029,T032] C3 call sites — `agents conformance` and `routing preview` pass `context_mode=False` and never require the runtime; conformance gains the "non-Claude refuses Context Mode" check (FR-023). `agents plan` resolves Context Mode from config: on, it prints the exact Context Mode argv (`--mcp-config`, `--strict-mcp-config`, `--settings`, `--disallowedTools`), the `prewrite` files and the `ArgvSpec.env` keys; a preflight refusal prints the reason and its remedy (`dkify agents context-mode bootstrap`) and exits 1 (US-4 edge cases) — `src/dkify/agents_cli.py`, `src/dkify/routing_cli.py`, `tests/test_agent_runtime.py`, `tests/test_routing_policy.py`, `tests/test_context_mode.py`
- [ ] T031 [US4] [needs:T027,T016] C8 — every command in the vendored `hooks/hooks.json` rewritten (never raw): `${CLAUDE_PLUGIN_ROOT}` resolved, prefixed `CLAUDE_CONFIG_DIR=<q(run/cfg)> NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9 <q(node)>`, pinned event set enforced, merged with the recorders into `<run>/claude-settings.json`; `SERVER` = marker node + `server.bundle.mjs` with `CONTEXT_MODE_DIR=<run>/cm`, `CTX_FETCH_STRICT=1` and the proxy neutraliser, never the package's start script; `<run>/mcp.json` = project `.mcp.json` servers + `plugin_context-mode_context-mode`; never via `scaffold_mcp`. Planted violation, uncommitted: one un-prefixed hook fails the hook test. Quote the output, then revert (FR-029, FR-033, FR-041) — `src/dkify/agents/context_mode.py`, `tests/test_context_mode.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [ ] T032 [US4] [needs:T031,T024] C9 — `headless_invoke` with Context Mode on: `--mcp-config <run>/mcp.json` replaces 83's path, `--strict-mcp-config`, `--settings <run>/claude-settings.json`, `--disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade` followed by an option; `ArgvSpec.env` = `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, `CONTEXT_MODE_DIR`, `CTX_FETCH_STRICT` and never `CLAUDE_CONFIG_DIR`, `NODE_USE_ENV_PROXY` or `HTTPS_PROXY` (P-5); golden argv/env on and off (FR-029, FR-030) — `src/dkify/agents/claude.py`, `tests/test_context_mode.py`
- [ ] T033 [US4] [needs:T026,T029,T032,T017] C11 + C12 — `_execute_headless` takes `/tmp/dkify-context-mode.lock` via `acquire(wait_s=spec.timeout_s)` outside the agent's wall timeout, logs `context_mode_wait` (run id, pid); a wait past the timeout closes `timeout` / `context-mode-lock` with `extensions = []`, `context_mode {requested: true, loaded: false}`, `compactions = None` + `compaction_capture_unavailable` and no not-loaded event; a `PermissionError` opening the lock (a lock file another OS user owns) is a loud refusal naming the path, never a skip and never a run without the lock (US-4 edge case, contracts/context-mode-runtime.md §7); on close, `extensions` stamped only on proof of load (any regular file under `<run>/cm/`), else `loaded: false`, `context_mode_not_loaded` and a stderr warning, outcome unchanged; the lock path is a module constant the hermetic tests monkeypatch to `tmp_path`, so the real `/tmp` lock is only touched by T034's live tests (FR-031, FR-032, FR-033) — `src/dkify/runtime/invoke.py`, `tests/test_context_mode.py`
- [ ] T034 [US4] [needs:T033,T028,T018] C14 — live tests: SC-004 differential snapshot of `~/.claude`/`~/.npm` on vs. off (planted, uncommitted: drop the `CLAUDE_CONFIG_DIR` prefix → `~/.claude/context-mode/` appears; quote both change sets in `verification/gateneg.md`, then revert), two concurrent runs serialize, `kill -9` holder recovery (A-8: failure is a DKDEVOPS-418 blocker naming the marker, never a `/tmp` delete); pin the proof-of-load file name and narrow T033's check to it (FR-030, FR-031, FR-032, Verification 5–6) — `tests/test_context_mode_live.py`, `src/dkify/runtime/invoke.py`, `.dk/specs/017-run-v3-context-mode/verification/gateneg.md`
- [ ] T035 [docs] [needs:T034,T030] C13 — PR-C release-ledger entry under `## 3.0.0rc4`; PR body carries `## ⛔ HOLD MERGE — needs human sign-off (Philipp or Nick)` and the environment matrix with the `runner-manifest.json` pin (FR-040) — `docs/releases-3.0.md`

## Phase 7 — US-5 The pilot proves or disproves value (P2, PR-D)

*After PR-B and PR-C. Repo-only script; no egress; dk-os pin unedited.*

- [ ] T036 [US5] [needs:T035] D1 — `scripts/context-mode-replay.py` per `contracts/replay-report.md`: select the most recent qualifying dk-os `dk-implement` runs from ledger paths + checkout given as arguments (no baked paths); a base commit that cannot be checked out makes the case `unrunnable` (reason `checkout-failed`), never `error`, and the next candidate is drawn; throwaway worktree per case with the arm set through its config; baseline `off` first, a non-`pass` baseline makes the case `unrunnable` and skips the candidate; reviewer via `partial(run_headless, context_mode=False)`; outcome mapping from TaskOutcome status/cause + verdict; SPEND Σ over every invocation, null cost = `usd_per_run`, checked before each, halt at Σ ≥ `usd_per_feature`; stop reasons; verdict via `compare_results(baseline="off", candidate="context-mode", min_cases=10)`; per arm, an SC-002 check: each completed compaction's `tokens_before` equals the transcript's pre-compaction count, and at least one compaction was captured, else `sc002: fail` with the reason; writes `matrix.json`, `comparison.json`, `report.md` with per-arm columns, the SC-002 result and the verbatim sentences/sections (FR-034…FR-038, SC-002) — `scripts/context-mode-replay.py`, `tests/test_context_mode_replay.py`
- [ ] T037 [US5] [needs:T036] D2 — hermetic harness tests: outcome table, baseline-not-pass skips candidate, un-checkout-able base commit is `unrunnable` not `error`, SC-002 pass/fail (a `tokens_before` mismatch and an arm with zero compactions both fail), no egress and the dkify under test (every invocation's env has `DK_TELEMETRY=0`, `load_binding(worktree) is None` per worktree, a `pin.evaluate` kind other than `ok`/`warn` refuses before the first case, the pin file is byte-unchanged after the run), SPEND halt incl. the null-cost ceiling and one-invocation overshoot bound, unrunnable excluded from comparison, no path anywhere in output, verbatim report text and both required sections (FR-035…FR-038) — `tests/test_context_mode_replay.py`
- [ ] T038 [US5] [needs:T037] [intent:verify] D3 — run the live replay on Philipp's dk-os ledgers/checkout; commit path-free evidence including the per-arm SC-002 result; post the verdict (go / no-go / extend with the failed condition) to DKDEVOPS-418 with @Philipp before 2026-10-11 (FR-036, FR-038, SC) — `.dk/specs/017-run-v3-context-mode/verification/matrix.json`, `.dk/specs/017-run-v3-context-mode/verification/comparison.json`, `.dk/specs/017-run-v3-context-mode/verification/report.md`

## Phase 8 — US-6 The 3.5 line knows why (P3, PR-E)

*Gated on #508–#512 reaching `main`; until then it is the unchecked box in PR-B's body.*

- [ ] T039 [US6] [docs] [needs:T022] E1 — on `main`, add `DKDEVOPS-418-B001` with the brief's Workaround / Status / Affects / Needs text (FR-039) — `.dk/specs/001-dkv3-port/memory/blockers.md`

## Phase 9 — Polish & Cross-Cutting

- [ ] T040 [intent:verify] [needs:T022,T035,T038] SC-006 green per PR: the `.dk/gates.yaml` `pytest` command verbatim (`uv run … python -m pytest tests -q -n auto`; `.dk/.venv` does not exist in this worktree), wheel job (package data present, ELv2 package absent), `dkify tag check` (`[FROZN]`, `[NOLOG]`, `[NOHRN]`), CI `hygiene`; `git diff --stat` shows `PINNED` and the four frozen schemas untouched — `.dk/specs/017-run-v3-context-mode/verification/green.md`
- [ ] T041 [docs] [needs:T040] FR-040 process trail: the three Plane sub-items under DKDEVOPS-418 quoted in every PR body; #526 raised (`usage` omits secondary calls, cite 85's fixture) before PR-B opens; `[DONE]`/`[FAIL]`/`[WIP]` comment per PR; record the run in `memory/changelog.md` — `.dk/specs/017-run-v3-context-mode/memory/changelog.md`

---

## Dependencies & Execution Order

```
T001 ─┬─ T004 ── T007 ── T006 ─┬─ T010 (also T009) ──────┐
      │                        ├─ T019 ── T020 ─────────┤
      │                        └─ T008, T011, T012 (P) ─┤
      └─ T005 ── T009 ── T013 ── T042 ─┐                │
T003 ─┬─ T014 ─────────────────────────┴─ T015          │
      └─ T013 (also T009)                               │
                 T016 (T013,T014)                       │
       T017 (T010,T015,T016) ── T018 (also T002) ───────┴─ T022  ═══ PR-B done
T022 ─┬─ T023 ┐
      ├─ T024 ┼─ T029 ─────────────────┐         │
      ├─ T025 ── T027 ─┬─ T028 ────────┼─────────┤
      │                └─ T031 ── T032 ┴─ T030 ──┤
      └─ T026 ─────────────────────── T033 ── T034 ── T035  ═══ PR-C done
T035 ── T036 ── T037 ── T038                     ═══ PR-D done
T022 ── T039 (waits on #508–#512 on main)        ═══ PR-E
T022, T035, T038 ── T040 ── T041
```

**Critical path** (21 tasks by `[needs:]`): T001 → T005 → T009 → T013 → T042 → T015 → T017 → T018 →
T022 → T025 → T027 → T031 → T032 → T033 → T034 → T035 → T036 → T037 → T038 → T040 → T041. The
reuse of DKOSPLAT-87 (T013, T042) now sits on it. `dkify graph critical-path`, which also
serializes rows on shared files, reports 28 deep. The live tasks T018, T034 and
T038 are on it and are the long poles (real `claude` + `node`, SPEND-bounded).

**Shared files that serialize rows** (by declaration, not by `[needs:]` alone):
`src/dkify/agents/claude.py` (T009, T013, T016, T024, T032), `src/dkify/runtime/invoke.py`
(T010, T017, T029, T033, T034), `src/dkify/run_sync.py` (T007, T019),
`verification/gateneg.md` (T004, T007, T015, T029, T031, T034, T042),
`tests/test_run_sync.py` (T004, T007, T019), `src/dkify/agents/context_mode.py` (T027, T031),
`src/dkify/agents_cli.py` (T028, T030), `docs/releases-3.0.md` (T022, T035),
`src/dkify/agents/runtime.py` (T005, T024, T042), `pyproject.toml` (T002, T025),
`tests/test_context_mode.py` (T025, T027–T033), `tests/test_compaction_capture.py`
(T014–T017), `tests/test_claude_usage_accounting.py` (T009, T010),
`tests/test_tags.py` (T003, T013, T042), `tests/test_agent_runtime.py` (T005, T024, T030),
`tests/test_execution_worker.py` (T004, T006, T029), `tests/test_auto_pipeline.py` (T012, T026),
`tests/test_schemas.py` (T006, T020), `tests/test_context_mode_live.py` (T018, T034),
`tests/test_context_mode_replay.py` (T036, T037).

**Parallel opportunities** (12): T002 ‖ T003 (setup); T005 ‖ T004; T008 ‖ T011 ‖ T012 after
T006; T014 ‖ the US-1 chain and T013/T042; T019/T020 ‖ T010–T017; T021 any time; T023 ‖ T024 ‖ T025 ‖ T026 at
the start of PR-C; T028 ‖ T031.

## Implementation Strategy

1. **PR-B (Phases 1–5) first, MVP**: the byte-identity test (T004) is proven red and committed
   as strict `xfail`. The per-version rebuild (T007) then turns v1/v2 green, and the fields (T006)
   land on a wire that already ignores them. US-1, US-2 and US-3 are all P1 and share Phase 2; after T007/T006 the three
   chains run in parallel lanes (accounting in `claude.py`→`invoke.py`, compactions in
   `runtime/compaction.py`, wire in `run_sync.py`/`schemas/`). Complexity: **high** — the
   transcript reader and the per-version rebuild carry the risk.
2. **PR-A (T021)** is independent and should be pushed early: #505 reviewers need it.
3. **PR-C (Phase 6)** rebases on PR-B. Four independent openers (config, capability, lock data,
   liveness), then a mostly serial chain through `context_mode.py` → `claude.py` → `invoke.py`.
   Complexity: **high** — isolation (SC-004) and serialization are verified only live. Holds
   for human sign-off.
4. **PR-D (Phase 7)**: harness + hermetic tests, then the live run against the 2026-10-11
   deadline. Complexity: **medium** code, **high** wall time.
5. **PR-E (Phase 8)**: one paragraph, blocked externally on #508–#512.
6. **Schema consolidation for `/dk-swarm`**: T006 (record schema), T019/T020 (wire schema) are
   the schema rows; keep them in their own wave.

## Notes

- `src/dkify/agents/context_mode.py` (module) and `src/dkify/agents/context_mode/` (data dir,
  no `__init__.py`) share a name, as the plan lays out. The import system resolves the module,
  and the data is read through `importlib.resources.files("dkify.agents") / "context_mode"`.
  T025 checks this; if the wheel build or a type checker objects, rename the data dir to
  `context_mode_data/` and record the deviation in `plan.md`.
- No `tests/test_liveness.py` exists; `liveness.acquire` is covered in
  `tests/test_auto_pipeline.py`, so T026 extends that file.
- T001: the cherry-pick is already present as `0c9e6ed3` (same content as `498e736736`).
- T021: the follow-up commit already exists locally in `_wt/dkify-505-contract`; the row checks,
  pushes it and posts the comment.
