# Data model — 017-run-v3-context-mode

Python dataclasses are the source of truth (`stack.md` → Patterns → Schemas). Every new field is
typed and defaulted, so every existing keyword constructor keeps working unchanged.

## 1. `Envelope` (`src/dkify/agents/runtime.py`, frozen) — extended

| Field | Type | Default | Rule |
|---|---|---|---|
| `prompt_tokens` | `int \| None` | existing | uncached input, Σ over models when sourced from `modelUsage` |
| `completion_tokens` | `int \| None` | existing | output − thinking (86's disjoint rule, per model) |
| `thinking_tokens` | `int \| None` | existing (86) | Σ per-model thinking; `None` if any entry is unsplittable |
| **`cache_read_tokens`** | `int \| None` | `None` | Σ `cacheReadInputTokens`, else `usage.cache_read_input_tokens` |
| **`cache_write_tokens`** | `int \| None` | `None` | Σ `cacheCreationInputTokens`, else `usage.cache_creation_input_tokens` |
| **`usage_source`** | `str \| None` | `None` | `"modelUsage"` or `"usage"`; `None` for non-Claude adapters |

Validation: `type(x) is int and x >= 0`; a `bool` is never a count. A failing value is `None`.

## 2. `TokenUsage` (`src/dkify/ledger/schema.py`) — extended

| Field | Type | Default |
|---|---|---|
| `prompt`, `completion`, `thinking` | `int \| None` | existing |
| **`cache_read`** | `int \| None` | `None` |
| **`cache_write`** | `int \| None` | `None` |

- `total` (property) is **unchanged**: `prompt + completion + thinking`.
- **`context_size`** (property, never serialized): `prompt + (cache_read or 0) + (cache_write or 0)`,
  `None` when `prompt` is `None` (FR-005).

## 3. `Run` (`src/dkify/ledger/schema.py`) — extended

| Field | Type | Default | Semantics |
|---|---|---|---|
| **`compactions`** | `list[dict] \| None` | `None` | `None` not observable; `[]` observed none; else `Compaction` dicts |
| **`extensions`** | `list[dict]` | `[]` | `ExtensionStamp` dicts; `[]` none loaded |
| **`agent_profile`** | `str \| None` | `None` | always `None` from dkify adapters |

New keys inside the existing free-form `result` dict:

| Key | Type | Present when |
|---|---|---|
| `usage_source` | `"modelUsage" \| "usage"` | a Claude envelope was parsed |
| `usage_basis` | `"session-cumulative"` | `spec.resume_token` was set |
| `compaction` | `{attempts: int, completed: int, source: "transcript" \| "hooks"}` | compactions not `None` |
| `context_mode` | `{requested: bool, loaded: bool}` | Context Mode was requested |
| `context_mode_off` | `{reason: str}` | config asked for it and a dispatched execution forced it off |
| `timeout` | existing shape; new `reason: "context-mode-lock"` | lock wait exceeded |

Storage: SQLite `payload` JSON (`store/runs.py`), no migration. `schemas/dk.run.v1.json`
regenerated additively.

## 4. `Compaction` (dict inside `Run.compactions`)

| Field | Type | Rule |
|---|---|---|
| `at` | ISO-8601 string, tz-aware | boundary line's `timestamp`; hooks-only: the SessionStart event's `at` |
| `trigger` | `"auto" \| "manual"` | `compactMetadata.trigger`; hooks-only: the paired PreCompact's |
| `tokens_before` | `int \| None` | `compactMetadata.preTokens`; hooks-only `None` |
| `tokens_after` | `int \| None` | `compactMetadata.postTokens`; hooks-only `None` |
| `rereads_after` | `int \| None` | `|files_read(tool_calls(record ∣ ended_at=Bᵢ)) ∩ files_read(tool_calls(record ∣ started_at=Bᵢ))|`, Bᵢ = the boundary's `timestamp`; DKOSPLAT-87's reader and the `files_read` helper `score_run` uses (amendment X-2); hooks-only, unreadable log or `Unmeasured` → `None`; `0` = none observed |

Only boundaries with `at >= run.started_at`.

### 4a. "A file read" — `files_read(log: ToolLog) -> frozenset[str]` (`src/dkify/agents/runtime.py`, beside `ToolLog`)

DKOSPLAT-87's `ToolLog`/`ToolCall` are reused as-is. The new piece is this single helper:
`{c.read for c in log.calls if c.read} ∪ {p for c in log.calls for p, _ in c.shell_reads} ∪
{p for c in log.calls for p in c.shell_partial}`. Spans are dropped. `score_run` computes
`EfficiencyScore.files_read = len(files_read(log))` (refactored onto it, behaviour unchanged), and
the compaction reader intersects its before/after sets. Paths are kept in memory only to count
them; nothing but the integer leaves (`[PRIVY]`, `[NOLOG]`).

## 5. `CompactionSummary` (`Run.result["compaction"]`)

`attempts` (valid PreCompact lines), `completed` (`len(compactions)`), `source`.
Invariant: `completed <= attempts` when `source == "hooks"`; with `transcript` a boundary
without a recorded PreCompact is still counted (the transcript is authoritative for completion).

## 6. `ExtensionStamp` (dict inside `Run.extensions`)

`{name: str, version: str, patch_sha: str | None}`; dkify writes only
`{"name": "context-mode", "version": "1.0.169", "patch_sha": None}`, and only on proof of load.

## 7. `InvocationSpec` / `Capabilities` (`src/dkify/agents/runtime.py`) — extended

- `InvocationSpec.context_mode: bool = False` — the resolved decision (never `None` here).
- `Capabilities.context_mode: bool = False` — `True` for Claude only.

## 8. `ContextModeRuntime` marker (`~/.dk/runtimes/context-mode-1.0.169-<ABI>/.dkify-runtime.json`)

`{version, lock_sha256, node_path, node_version, abi, platform, proxy_probe}` — see
`contracts/context-mode-runtime.md` §3. Ready iff every field matches the current node and the
shipped lock.

## 9. Lock holder (`/tmp/dkify-context-mode.lock` content, existing `liveness` shape)

`{run_id, pid, host, acquired_at}` — written by `acquire`, read on contention.

## 10. Replay entities (harness only, `contracts/replay-report.md`)

- **ReplayCase**: `case_id = "<feature>/<task_id>"`, source run id (not committed), base commit,
  `model_alias`.
- **ArmResult** (one matrix row): `model_alias ∈ {off, context-mode}`, `case_id`, `outcome`,
  `cost_usd`, `latency_s`, `retries`, plus reported-only `peak_context`, `compactions`,
  `bailed_attempts`, `rereads_after[]`, `wall_s`.
- **PilotReport**: exercised/unrunnable counts, stop reason, per-arm metrics, `eligible`, verdict.

## State transitions

```
build()  ──refuse──▶ UnsupportedInvocation (no run started)
   │ context_mode resolved (config ∧ ¬execution) or explicit
   ▼
_execute_headless ── run_start (+context_mode_off) ──▶ lock? ──wait──▶ context_mode_wait
   │                                                        └─timeout─▶ outcome=timeout (context-mode-lock)
   ▼
_await_agent ──▶ parse_envelope (usage_source) ──▶ read_compactions ──▶ proof of load
   │                                                   └ none ─▶ compactions=null + compaction_capture_unavailable
   ▼                                                             └ cm empty ─▶ context_mode_not_loaded + stderr warning
ledger.save ──▶ project_sync_run(v1|v2: three-key tokens; v3: full) ──▶ _validate
```
