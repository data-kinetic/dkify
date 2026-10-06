# Implementation Plan — 017-run-v3-context-mode

**Branch**: `feat/dkdevops-418-context-mode-pilot` (line `release/3.0`)
**Date**: 2026-10-05
**Spec**: [`spec.md`](spec.md) · **Brief (binding)**: [`briefs/00-run-v3-context-mode-opt-in.md`](../../../briefs/00-run-v3-context-mode-opt-in.md)
**Ticket**: Plane DKDEVOPS-418

## Summary

> **Retargeted 2026-10-06 (brief "Retarget", Philipp's decision, D044; binding).** This plan now
> delivers the `dk.run.v3` record and contract only, in **one PR** to `release/3.0`: PR-A (landed)
> and PR-B, plus two new components, **R1** (golden vectors) and **R2** (removal of the inert
> opt-in). PR-C (US-4) is moot on 3.0; PR-D (US-5) and PR-E (US-6) move to the 3.6 feature. Their
> sections below are kept, marked out of scope, as the 3.6 feature's design input.
> `contracts/context-mode-runtime.md` and `contracts/replay-report.md` are kept for the same
> reason. **R0** = `schemas/dk.run.v3.json` + the golden vectors (this feature) +
> `schemas/dk.run.sync.v3.json` (external: spec 030 S7, T070/T071). DK-OS pins the `release/3.0`
> merge commit, never a branch SHA.

**Primary requirement**: make every headless Claude run record tell the truth — cache reads,
cache writes, every model, compactions and an extension cohort — as `dk.run.v3`, with v1/v2
byte-identical; record golden vectors for it; and remove the inert `claude.context_mode` opt-in.
*(Out of scope since 2026-10-06: shipping Context Mode 1.0.169 as an opt-in and the A/B replay.)*

**Technical approach**: extend, never fork. Every change lands on a row of the brief's Reuse map
(34 rows, verified against this tree in `research.md` R-1; rows 15–23, 27–30 and 34 are out of
scope since the Retarget). One genuinely new module, `runtime/compaction.py` (row 12), and one new
fixture set, `fixtures/contracts/dk-run-v3/` (R1). Everything else is a field, a branch or a
keyword on an existing symbol. Delivery is one PR (FR-040, amended).

## Technical Context

| Dimension | Value |
|-----------|-------|
| Language/Version | Python ≥ 3.11 (CI 3.11/3.13/3.14). No Node: the Context Mode runtime is out of scope (Retarget) |
| Primary Dependencies | none new. No ELv2 package and no `context-mode` package data in the wheel (T040 checks) |
| Storage | ledger SQLite `payload` JSON + `.dk/runs/<run_id>/` (no migration); golden vectors in `fixtures/contracts/dk-run-v3/v1.json` (repo only, not in the wheel) |
| Testing Framework | pytest ≥ 8, hermetic fixtures; `@pytest.mark.live` gated on `DK_CLAUDE_LIVE=1` + `claude`/`node` on PATH |
| Target Platform | local dkify CLI (macOS/Linux). Hosted E2B and `dkify.execution serve`: accounting yes, Context Mode forced off |
| Project Type | CLI / library |
| Performance Goals | no measurable cost on the run close: one pass over the session log for boundaries, plus two passes of DKOSPLAT-87's `tool_calls` per compaction for `rereads_after` (runs compact a handful of times at most); lock wait outside the agent's wall timeout |
| Constraints | `[FROZN]` v1/v2 bytes; unknown = null; no path leaves the reader; full suite at most 3 xdist workers on this machine (`PYTEST_XDIST_AUTO_NUM_WORKERS=3`) |
| Scale/Scope | 43 FRs (FR-022–FR-039 out of scope), ~20 files touched, 1 new module, 1 new fixture set, 1 PR |

No `[NEEDS RESEARCH]` remains; every question is answered in `research.md` (R-1…R-11).

## Constitution Check

No `.dk/memory/constitution.md`; gates are `.dk/memory/principles.md` and the active tags.

| Gate | Status | Notes |
|------|--------|-------|
| Simple — build only what is asked | PASS | the inert opt-in is removed rather than kept unread (FR-043); 030 S7 (`sync_schema(3)`, negotiation, v3 enqueue) explicitly not built (FR-020); no per-model wire breakdown; no default-on |
| Complete — verified | PASS (planned) | every FR maps to a test or a named PR-checklist guideline (Testing strategy) |
| Plan before code | PASS | this plan; PreToolUse hook enforces it |
| `[NODUP]` | PASS | no sibling of `transcript_probe`, `liveness.acquire`, `dkd_runtime`, `compare_results`, `project_sync_run`, or of DKOSPLAT-87's `tool_calls`/`score_run`: `rereads_after` reuses `tool_calls`, its session-log lookup is factored out as `session_logs` (not copied, no cwd-munging helper), and the "files read" set is one helper `score_run` is refactored onto. DKOSPLAT-86's output/thinking split is factored into the per-model helper, not copied. Rule (Philipp, 2026-10-05): no two open PRs implement the same thing, so for DKOSPLAT-83…90 import or stack. A copy that cannot be avoided gets a test asserting equality with the source |
| `[FROZN]` (active) | PASS | `PINNED` and the four frozen files untouched; `dk.run.v3` not pinned |
| `[NOLOG]` (active) | PASS | no env value, path or tool output in transcript events or the record; recorder drops `custom_instructions` |
| `[NOHRN]` (active) | PASS | nothing writes under `harness/` |
| Attribution (`.dk/memory/attribution.md`) | PASS | Dkify author + trailer on every commit; no agent co-author lines |
| Working-tree hygiene (rule 7) | N/A | no scaffold commit; `CLAUDE_SETTINGS` and `scaffold_extras` deliberately untouched |

## Project Structure

```
src/dkify/
├── agents/
│   ├── runtime.py            # Envelope +cache_read/cache_write/usage_source; files_read(log) beside ToolLog (X-2, shared with score_run); R2 removes InvocationSpec/Capabilities.context_mode
│   ├── base.py               # R2 removes supports()'s context_mode refusal
│   └── claude.py             # parse_envelope (modelUsage Σ); headless_invoke (+--settings always); session_logs() factored out of tool_calls (DKOSPLAT-87); R2 removes context_mode=True
│   # out of scope (US-4): agents/context_mode.py and its context_mode/ package data
├── runtime/
│   ├── compaction.py         # NEW — HOOK_SCRIPT, settings fragment, read_compactions (boundaries only), count_rereads (DKOSPLAT-87's tool_calls + files_read; no tool_use parser)
│   └── invoke.py             # _await_agent fills tokens/compactions/extensions/result (build(context_mode=…) and the lock: out of scope)
├── ledger/schema.py          # TokenUsage +cache_read/cache_write, context_size; Run +compactions/extensions/agent_profile
├── run_sync.py               # _WIRE[3]; run_projection_schema(3); per-version tokens rebuild
├── schemas/__init__.py       # EXPORTS["dk.run.v3"]
├── telemetry/spans.py        # cache-inclusive input_tokens + 4 attributes
├── pipeline/
│   └── auto.py               # five-key rollup; compactions None; extensions union
├── tags/budgets.py           # score_run: files_read via the shared helper, behaviour unchanged (X-2)
└── config/registry.py        # R2 removes claude.context_mode (T023 added it)
schemas/dk.run.v3.json        # NEW, generated
schemas/dk.run.v1.json        # regenerated additively
fixtures/contracts/dk-run-v3/ # NEW (R1) — v1.json golden vectors (RFC 8785 bytes + digests, invalid cases), README.md
# out of scope: liveness.py wait_s, agents_cli/routing_cli Context Mode, scripts/context-mode-replay.py
tests/
├── test_run_sync.py          # byte-identity (red first), v3 projection, schema-file equality
├── test_claude_usage_accounting.py   # NEW — Acceptance 1–4 on the 85/86 fixtures
├── test_compaction_capture.py        # NEW — Acceptance 5–8b, recorder, parser [ZVAL]
├── test_tags.py                      # session-log builder hoisted out; session_logs + files_read equality tests
├── claude_log_fixtures.py            # NEW — DKOSPLAT-87's `_claude_log` builder, hoisted from test_tags.py, + compact_boundary lines
├── test_dk_run_v3_vectors.py         # NEW (R1) — vector bytes/digests, schema validation, invalid cases rejected
├── test_context_mode_live.py         # NEW — live step 4 only (DK_CLAUDE_LIVE; T018). Steps 5–6 out of scope
├── test_agent_runtime.py, test_config_registry.py, test_no_orphan_config_keys.py   # R2 removes the opt-in's tests/exemption
├── test_execution_worker.py          # byte-identity of the hosted run (T004/T006)
├── test_telemetry_projection.py      # extended: new fields still scrub to v1
├── test_auto_pipeline.py             # five-key rollup (T012)
└── fixtures/compaction/              # NEW — transcripts + hook-event JSONL
docs/tech/agents.md            # R2 removes the claude.context_mode paragraph (T023 added it)
docs/releases-3.0.md           # one entry under ## 3.0.0rc4 (T022)
pyproject.toml                 # `live` marker description gains DK_CLAUDE_LIVE (no package data)
.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md   # attribute table + "sink is dormant"
.dk/specs/017-run-v3-context-mode/verification/          # gateneg.md, green.md (T040), operator sign-offs
```

## Phase 0 — Research

See [`research.md`](research.md). Decisions in brief:

- **R-2 Accounting source**: sum `modelUsage` when every entry is integer-complete, else `usage`;
  86's disjoint rule per model; source recorded.
- **R-3 Byte identity**: rebuild `tokens` per version inside `project_sync_run`; v1/v2 keep the
  keys present among the three.
- **R-4/R-5 Compactions**: per-run `--settings` with stdlib-only recorders; one transcript pass
  for boundaries; X-2 re-reads from DKOSPLAT-87's `tool_calls` split at each boundary's
  timestamp, through the `files_read` helper `score_run` shares; hooks-only fallback; null when blind.
- *R-6 to R-10 are out of scope since 2026-10-06 (Retarget) and kept as the 3.6 feature's design input:*
- **R-6 Runtime**: the `dkd_runtime` layout; `npm ci --ignore-scripts` + one native rebuild + two
  probes + marker.
- **R-7 Decision point**: `build()` resolves and enforces Context Mode; preflight before any agent.
- **R-8 Serialization**: `/tmp` `flock` via `liveness.acquire(wait_s=spec.timeout_s)`.
- **R-10 Replay mapping**: TaskOutcome status/cause + review verdict → `compare_results` outcome.

## Phase 1 — Design

- [`data-model.md`](data-model.md) — `Envelope`, `TokenUsage`, `Run`, `Compaction`,
  `ExtensionStamp`, spec/capability flags, marker, replay entities, state transitions.
- [`contracts/dk.run.v3.md`](contracts/dk.run.v3.md) — the canonical contract and binding
  encoding, verbatim (PR-A's artifact).
- [`contracts/compaction-events.md`](contracts/compaction-events.md) — per-run settings file,
  hook-event line, reader table.
- [`contracts/context-mode-runtime.md`](contracts/context-mode-runtime.md) — *design input for
  the 3.6 feature (US-4, out of scope here)*: config key, bootstrap CLI, marker, per-run files, the
  P-7 invocation, refusals, lock, transcript events.
- [`contracts/replay-report.md`](contracts/replay-report.md) — *design input for the 3.6 feature
  (US-5, moved there)*: harness CLI, `matrix.json`, `comparison.json`, `report.md`.
- [`quickstart.md`](quickstart.md).

## Component breakdown

Dependency order inside each PR is top to bottom. `→` names what a component needs.

### PR-A — the contract (rides `docs/030-spec-kit`, worktree `_wt/dkify-505-contract`)

| # | Component | Change |
|---|---|---|
| A1 | `contracts/dk.run.v3.md` (this spec) | done in this plan; lands with PR-B on this branch |
| A2 | #505 follow-up commit | one commit `docs(030): dk.run.sync.v3 carries dk.run.v3 (DKDEVOPS-418)` editing only `contracts/dk.run.sync.v3.md`, `spec.md` FR-054, `tasks.md` T071, US-7 scenario 1 (brief "#505 handling"); one comment on #505. No rewrite of reviewed commits |

### PR-B — the record (rows 1–8, 11–14, 24, 25, 31–33)

| # | Component | Row | → | Change |
|---|---|---|---|---|
| B0 | cherry-pick `498e736736` | — | — | first commit, no `-x` |
| B1 | byte-identity test (red) | 6 | — | `tests/test_run_sync.py`: a record with every new field vs. stripped; v1, v2, `scrub_run`, worker hosted `run` — RFC 8785 equal. Red run quoted. Red cases committed `xfail(strict=True)` (the whole-suite gate rolls back a failing commit). The markers come off in B4 (v1/v2) and B3 (worker) |
| B2 | `Envelope` fields | 2 | — | `cache_read_tokens`, `cache_write_tokens`, `usage_source` |
| B3 | `TokenUsage` / `Run` fields | 3, 4 | B4 | + `context_size` property; regenerate `schemas/dk.run.v1.json` |
| B4 | per-version `tokens` rebuild | 6 | B1 | `project_sync_run`; lands before B3, because B3 alone makes every v1/v2 projection raise; B1's v1/v2 cases go green; planted revert (uncommitted, quoted) re-reds it |
| B5 | `_WIRE[3]`, `run_projection_schema(3)` | 7 | B3 | v3 defaults for pre-v3 records |
| B6 | `EXPORTS["dk.run.v3"]` + `schemas/dk.run.v3.json` | 8 | B5 | generated; test asserts file == builder |
| B7 | `parse_envelope` Σ `modelUsage` | 1 | B2 | per-model disjoint helper; fallback; type-strict |
| B8 | `runtime/compaction.py` | 12 | B17, B18 | `HOOK_SCRIPT`, `settings_fragment(events_path)`, `read_compactions` (boundaries and hook events only), `count_rereads` (X-2: `integration.tool_calls` before/after each boundary, intersected through `files_read`); no `tool_use` parser |
| B9 | `--settings <run>/claude-settings.json` on every headless Claude run | 13, 14 | B8 | via `ArgvSpec.prewrite`; run dir = `spec.result_path.parent` |
| B10 | `_await_agent` close | 5, 31 | B3, B7, B8 | tokens, `usage_source`, `usage_basis`, compactions + summary, `extensions = []`, `compaction_capture_unavailable` |
| B11 | telemetry v1 regression test | 11 | B3 | no code change |
| B12 | OTLP spans + `otlp-spans.md` | 24 | B3 | cache-inclusive `gen_ai.usage.input_tokens`, `cache_read`/`cache_creation`, `dk.compactions.count`, `dk.extensions`; doc says sink is dormant |
| B13 | dk-auto rollup | 25 | B3 | five keys, same `None → 0` rule; `compactions = None`; `extensions` union |
| B14 | `live` marker | 32 | — | `DK_CLAUDE_LIVE=1` in `pyproject.toml` |
| B15 | release-ledger entry | 33 | — | one entry under `## 3.0.0rc4` |
| B16 | live test, Context Mode off | — | B10 | Verification 4 (skips in CI) |
| B17 | `ClaudeIntegration.session_logs(session)` | 12 | B7 | factored out of DKOSPLAT-87's `tool_calls` (session-id check, `_projects_dir().glob("*/<session>.jsonl")`, its `Unmeasured` reasons); `tool_calls` calls it, unchanged; the compaction reader's transcript fallback. Replaces the planned cwd-munging helper: `transcript_probe` is untouched |
| B18 | `files_read(log)` beside `ToolLog` | 12 | B17 | the one "files read" set; `score_run` refactored onto it with behaviour unchanged; equality test + planted violation |

### Retarget — R1 and R2 (2026-10-06, in the one PR)

| # | Component | → | Change |
|---|---|---|---|
| R1 | `dk.run.v3` golden vectors (T043) | B5, B6 | `fixtures/contracts/dk-run-v3/v1.json` + `README.md`, following `fixtures/contracts/dkos-run-sync/`: valid vectors (pre-v3 projected to v3; Claude with every field and `rereads_after` int and `null`; non-Claude with null cache counts; observed-none `compactions: []`), each with its RFC 8785 bytes and `sha256`; `invalid[]` the v3 schema rejects. `tests/test_dk_run_v3_vectors.py` regenerates under `DKIFY_REGENERATE_CONTRACT_FIXTURES=1` and otherwise fails on drift. Recorded once here; DK-OS and Rocksteady vendor it (FR-042) |
| R2 | remove the inert opt-in (T044) | C1, C2 (landed) | delete `claude.context_mode`, its orphan-key exemption, `InvocationSpec.context_mode`, `Capabilities.context_mode` and Claude's `True`, the `supports()` check, the `docs/tech/agents.md` paragraph and their tests, through the gate. Proof: `git grep -n context_mode -- src` prints nothing (FR-043) |

### PR-C — the opt-in (rows 15–23) — out of scope since 2026-10-06: moot on 3.0

C1 and C2 landed (T023, T024) and are removed by R2. The rest is the 3.6 feature's design input.

| # | Component | Row | → | Change |
|---|---|---|---|---|
| C1 | `claude.context_mode` | 15 | — | `Field(Bool(), default=False, doc=…)`; `docs/tech/agents.md` |
| C2 | spec/capability/`supports` | 16 | — | `InvocationSpec.context_mode`, `Capabilities.context_mode` (Claude `True`), refusal |
| C3 | `build(context_mode=None)` | 16 | C1, C2 | resolve; force off + `context_mode_off` on `run_context.execution`; refuse explicit; call sites: `agents conformance` and `routing preview` pass `False`; conformance gains the refusal check |
| C4 | package data | 17 | — | `src/dkify/agents/context_mode/package.json`, `package-lock.json`; `pyproject.toml` include |
| C5 | `agents/context_mode.py` runtime | 17 | C4 | `runtime_dir`, `identity`, `_ready`, `ensure`, bootstrap command list, probes, marker |
| C6 | `dkify agents context-mode bootstrap [--check]` | 18 | C5 | Typer sub-command |
| C7 | preflight + `ask` refusal | 16, P-6 | C5 | called from `build()` before `headless_invoke` |
| C8 | hook rewrite + server entry + `mcp.json` | 20, P-3/P-4 | C5, B8 | merged with recorders into `claude-settings.json`; never `scaffold_mcp` |
| C9 | `headless_invoke` CM argv/env | 13, 21, P-7 | C8 | `--mcp-config <run>/mcp.json` replaces 83's path; `--disallowedTools …ctx_upgrade` followed by an option; env `CONTEXT_MODE_DIR`, `CTX_FETCH_STRICT` only |
| C10 | `liveness.acquire(wait_s=)` | 19 | — | back-off to 1 s; existing call sites unchanged |
| C11 | lock in `_execute_headless` | 19, P-8 | C10 | `context_mode_wait`; lock-timeout record (FR-031) |
| C12 | proof of load | P-9 | C9 | `extensions` stamp or `context_mode_not_loaded` + stderr warning |
| C13 | release-ledger entry | 33 | — | one entry under `## 3.0.0rc4` |
| C14 | live tests | — | all | Verification 5, 6 (SC-004 differential, serialization, `kill -9` recovery) |

Rows 22 (stdin `/dev/null`, 84) and 23 (`model_id`, 85) are reused as-is — no code.

### PR-D — the pilot (rows 27–30) — out of scope since 2026-10-06: moved to the 3.6 feature

| # | Component | Change |
|---|---|---|
| D1 | `scripts/context-mode-replay.py` | selection, worktrees, arms via worktree config, reviewer partial, outcome mapping, SPEND Σ, stop reasons, `matrix.json`/`comparison.json`/`report.md` |
| D2 | hermetic harness tests | outcome table, SPEND halt incl. null-cost ceiling, baseline-not-pass skips candidate, no path in output, verbatim report sentences |
| D3 | the live replay + committed evidence | under `verification/`; posted to DKDEVOPS-418 with @Philipp |

### PR-E — 3.5 (row 34) — out of scope since 2026-10-06: moved to the 3.6 feature

| # | Component | Change |
|---|---|---|
| E1 | `DKDEVOPS-418-B001` in `.dk/specs/001-dkv3-port/memory/blockers.md` on `main` | after #508–#512 land; until then an unchecked box in PR-B's body |

## Testing strategy

Hermetic by default; the brief's Enforcement map is the test list. `[GATENEG]`: each new check
ships with a planted violation shown to make it fail. The violation is an uncommitted mutation. Its failing output is quoted in `verification/gateneg.md` and it is reverted before the task's gate, since every task commits only through the whole-suite `pytest` gate.

| Constraint / FR | Test | Planted violation |
|---|---|---|
| FR-016 v1/v2 byte identity | `test_run_sync.py::*byte_identical*` (red first, proven and committed strict-`xfail`) | revert the tokens rebuild → v2 fails |
| FR-015/017/018/019 v3 | `test_run_sync.py::*v3*`, `test_schemas.py`, `test_frozen_contracts.py`, `test_dkos_run_sync_contract.py` | invalid v3 record raises |
| FR-001…004 accounting | `test_claude_usage_accounting.py` (85/86 fixtures; Acceptance 1–4; bool rejected; Σ cost ±1e-9) | — |
| FR-008…014 compactions | `test_compaction_capture.py` (Acceptance 5–8b on session logs built with `tests/claude_log_fixtures.py`; `Unmeasured` → null; malformed lines; spaces in paths; recorder exits 0 on garbage stdin; recorder imports no dkify) | count PreCompact as compactions → Acceptance 5 fails; sum per-call reads instead of distinct files → 8a fails |
| FR-012 one "files read" set (X-2) | `test_tags.py`: `score_run(...).files_read == len(files_read(log))` on a mixed log; DKOSPLAT-87's score tests unmodified | an inline set in `score_run` that drops `shell_partial` → equality test fails |
| FR-006 rollup | `test_auto*` extension | — |
| FR-007 spans | `test_telemetry_spans*` extension | — |
| `[PRIVY]`/`[NOLOG]` | `test_telemetry_projection.py::test_whitelist_real_run_record` extended | — |
| FR-042 golden vectors (R1) | `test_dk_run_v3_vectors.py`: stored bytes == `canonical_bytes(project_sync_run(run, version=3))`, digest == `content_hash`, every stored `run` validates against `schemas/dk.run.v3.json`, every `invalid[]` case rejected by `jsonschema` and `_validate` | v3 projection drops `cache_write` → bytes and digest mismatch |
| FR-043 opt-in removed (R2) | the removal test (no `claude.context_mode` field, no `context_mode` attribute); `git grep -n context_mode -- src` empty | put the registry field back → `test_no_orphan_config_keys.py` fails |
| *Out of scope since 2026-10-06 (Retarget), rows kept as design input:* | | |
| FR-022…024 config/caps/dispatched-off | `test_context_mode.py`, `test_execution_worker.py` | remove the `execution` check → worker test fails |
| FR-025/026 pin + bootstrap | P-1 lock test; P-2 command-list test | — |
| FR-027/028 refusals | missing/mismatched marker, proxy probe, `ask` in both files | — |
| FR-029 invocation | golden argv/env with CM on and off; env never has `CLAUDE_CONFIG_DIR`/`HTTPS_PROXY` | one un-prefixed hook → hook test fails |
| FR-031 serialization | two-process `flock` test; lock-timeout record | — |
| FR-032 proof of load | empty `<run>/cm/` → `extensions == []` + event + warning | — |
| FR-030 / SC-004 isolation | live differential snapshot (Verification 5) | drop `CLAUDE_CONFIG_DIR` prefix → `~/.claude/context-mode/` appears |
| FR-034…038 pilot | `test_context_mode_replay.py` + live run | — |
| SC-006 green (T040) | the `.dk/gates.yaml` `pytest` command with `PYTEST_XDIST_AUTO_NUM_WORKERS=3`, `python -m dkify.schemas --check`, `check-frozen-schemas.py`, `dkify tag check`, no ELv2 package data in the wheel | — |

Live tests (`-m live`, `DK_CLAUDE_LIVE=1`) re-assert A-2's hook semantics, so a newer CLI fails
loudly. **Guidelines with no CI check** (verified only by the PR checklist, per FR-040): human
merge, merge order, one-PR delivery, #505 handling, the note on #526, the release-ledger entry.
The Plane items are operator-only.

## Deployment approach

dkify ships as a wheel from `release/3.0`; this feature adds no service. *(Rewritten 2026-10-06
for the Retarget.)*

1. **One PR** from `feat/dkdevops-418-context-mode-pilot` to `release/3.0`, titled
   `[DKDEVOPS-418] feat(run): dk.run.v3 — cache, compaction and extension accounting on every
   headless Claude run`. The top of its body states that it includes #525–#528, #492 and
   #531/#537 until they merge. Human-merged; body Problem → Changes → Evidence → Verify with quoted
   commands (`[PROOF]`); it quotes `git grep -n '"thinking"' -- src` with every hit classified
   (`[WHOLE]`). Draft: `verification/pr-body.md`.
2. **Merge order**: DKOSPLAT-83/-84/-85/-86, #492 and #531/#537 → `release/3.0` first, or with this
   PR; rebase onto #506/#507, whichever merges first (non-overlapping hunks). S7 (T070–T074) builds
   on this PR.
3. **R0**: `schemas/dk.run.v3.json` and the golden vectors land here; `schemas/dk.run.sync.v3.json`
   is spec 030 S7's (T070/T071), an external dependency. **DK-OS pins the `release/3.0` merge
   commit, never a branch SHA**: this branch's commits change when it rebases onto the PRs it is
   stacked on. `dk.run.v3.json` joins `PINNED` only after DK-OS pins it (030 FR-055).
4. **Before the PR opens**: the note on #526 that `usage` omits secondary calls (cite 85's fixture).
   The Plane items are the operator's.
5. **Hosted**: nothing changes until DK-OS re-pins; then accounting runs in the sandbox ledger and
   leaves as `dk.execution.result.v2` (unchanged).

## Risks and open items

| Item | Effect | Handling |
|---|---|---|
| R0's `dk.run.sync.v3` half is not built here | DK-OS and Rocksteady cannot pin all of R0 from this PR alone | external dependency on spec 030 S7 (T070/T071), owner 030's; this PR delivers `_WIRE[3]`, which S7 consumes |
| *Out of scope since 2026-10-06 (US-4/US-5), kept for the 3.6 feature:* | | |
| A-8 stale `/tmp` marker after SIGKILL | a killed run could block the next | live step 6 decides; failure = blocker on DKDEVOPS-418 with the marker path, never a `/tmp` delete |
| #526 adopts the `modelUsage` sum first | B7 shrinks to cache fields | rebase; keep 86's disjoint rule as the single implementation |
| Claude CLI changes hook/transcript semantics | silent capture loss | live test re-asserts A-2; reader degrades to `hooks` or `null`, never `[]` |
| Proof-of-load file name unknown until live | P-9 check over-broad | hermetic test uses "any regular file under `cm/`"; live test pins the name and narrows it |
| Not enough passing baselines / $50 cap | pilot gives *extend* | harness reports the stop reason; FR-036 maps it to extend |
| DKOSPLAT-87 tool-call reader | duplication | resolved: stacked on #531/#537; no private reader. `rereads_after` uses `tool_calls`, `session_logs` and `files_read`. The PR body says the feature is stacked on #531/#537 and adds no second reader. If #531/#537 change before merge, rebase and re-run the B18 equality test |

## Complexity Tracking

| Area | Violation | Justification | Approved By |
|------|-----------|---------------|-------------|
| New transcript event `compaction_event_dropped` | brief row 31 names four events; FR-014 requires "a transcript note" for a dropped line without naming it | the note needs a type; it carries only the line number | plan (this file); revisit in review |
| ~~Node dependency for one opt-in~~ | out of scope since 2026-10-06 (US-4, moot on 3.0); no Node dependency ships | — | brief Retarget |
