# Data model: 004-context-mode-36

Every record here is local JSON or JSONL under the project's gitignored `.dk/runs/`, under
`<dk_home()>/runtimes/`, or under the replay's `--out`. Nothing is a database table. "Added"
means an additive field on an existing frozen record: never a rename or a removal.

## 1. Task attempt — `dk.task-attempt.v1` (existing, `.dk/runs/tasks.jsonl`)

Written only by `runlog.record_attempt` (via `taskrun._record`). Two additions:

| Field | Type | When present | Rule |
|---|---|---|---|
| `agent_session_id` | string | the attempt is recorded inside Claude Code: `detect_agent() == "claude"` **and** `CLAUDE_CODE_SESSION_ID` is set and non-empty | the variable's value, as is |
| `gates[].command` | string | always (every gate entry, and every `gate.result` event, which spreads the same record) | `gates.redact(GateResult.command)`: the command that actually ran, `{files}` expanded |

The two swarm writers that record lines with no agent (`swarm.py` setup failure, `merged`) stay
as they are. The frozen fixture `tests/fixtures/task-attempt.v1.json` gains both fields.

## 2. Usage record — `task.usage` event, `dk.task-usage.v1` (new, `.dk/runs/events.jsonl`)

Appended through `dkify.emit.event("task.usage", <message>, **record)` and nothing else; `ts`,
`event` and `message` are `emit.event`'s. Pinned by `tests/fixtures/task-usage.v1.json` (fields
added, never renamed). Full contract: `contracts/task-usage.md`.

| Field | Type | Notes |
|---|---|---|
| `schema` | `"dk.task-usage.v1"` | |
| `revision` | int ≥ 1 | 1 on first capture; `--recompute` appends `max + 1` |
| `run_id`, `feature`, `task`, `attempt` | as on the attempt | the join key is `run_id` |
| `agent` | string | the attempt's |
| `agent_session_id` | string \| null | the attempt's |
| `context` | `"session"` \| `"subagent"` \| null | which file held the verify call; null when unmeasured |
| `claude_version` | string \| null | the transcript lines' `version` |
| `window` | `{started_at, ended_at}` | RFC 3339 UTC, `ts − duration_ms` → `ts` |
| `model_id` | string \| null | the model with the most output tokens in the window |
| `models` | [string] \| null | every model id seen, sorted |
| `messages` | int \| null | distinct `message.id`s counted |
| `tokens` | `{prompt, completion, thinking, cache_read, cache_write}` | each int ≥ 0 or null |
| `usage_source` | `"transcript"` | |
| `usage_basis` | `"api-messages; compaction calls not included"` | |
| `compactions` | [`{at, trigger, tokens_before, tokens_after, rereads_after}`] \| null | null = not observable |
| `extensions` | [`{name, version, patch_sha}`] \| null | null = cohort unknown (main transcript unreadable); `[]` = none loaded |
| `context_mode` | `{requested: bool, loaded: bool}` \| null | null when the session was not started through the launcher |
| `unmeasured` | null \| `no-session-id` \| `transcript-missing` \| `verify-call-not-found` \| `window-empty` | |

State: an attempt has no usage record (capture not yet run) → one or more revisions. The latest
revision per `run_id` is the one export uses for that revision's line; every revision exports.

## 3. Run record — `dk.run.v3` (vendored, `schemas/dk.run.v3.json`)

The projection of (attempt, usage revision); mapping in `contracts/run-usage-export.md` §10.

## 4. Context Mode runtime (new, `<dk_home()>/runtimes/context-mode-1.0.169-<ABI>/`)

```
context-mode-1.0.169-<ABI>/
  .dkify-runtime.json     the marker (below), written last
  package.json            copied from scripts/context_mode/
  package-lock.json       copied from scripts/context_mode/
  node_modules/           npm ci --ignore-scripts; better-sqlite3 rebuilt
```

Marker `.dkify-runtime.json`:

| Field | Type | Rule |
|---|---|---|
| `schema` | `"dk.context-mode-runtime.v1"` | |
| `version` | `"1.0.169"` | the pin |
| `lock_sha256` | 64-hex | of the committed `package-lock.json` |
| `node_path` | absolute path | the node every spawn uses |
| `node_version` | string | `process.version` |
| `abi` | string | `process.versions.modules` |
| `platform` | string | `<platform>-<arch>` |
| `proxy_probe` | `"ok"` | the neutraliser blocked a fetch at bootstrap |

States: absent → (bootstrap) → ready. `check` = ready **and** every field equals the current
node, lock and platform, else mismatched (the launch is refused, naming `bootstrap`). A
bootstrap builds `.gen-<pid>-<rand>/` beside the target and `os.replace`s it in; a failed step
removes the generation and leaves any previous runtime untouched.

## 5. Session opt-in state (new, `<project>/.dk/runs/context-mode/<session-id>/`)

| Path | Content |
|---|---|
| `request.json` | `{schema: "dk.context-mode-request.v1", session_id, arm: "on"\|"off", version: "1.0.169", patch_sha: null, runtime: <abs>, requested_at}`; written before Claude starts |
| `mcp.json` | `{"mcpServers": {"plugin_context-mode_context-mode": SERVER}}` (`on`), `{"mcpServers": {}}` (`off`) |
| `settings.json` | `on`: the 14 rewritten Context Mode hooks + `permissions.deny` for `ctx_upgrade` + the guard-parity entries; `off`: `{}` |
| `sentinel/` | the server marker directory (R1 = A): `context-mode-mcp-ready-<server pid>` |
| `cfg/` | the hooks' `CLAUDE_CONFIG_DIR` |
| `cm/` | `CONTEXT_MODE_DIR`, the server's and hooks' state (holds tool output; never projected) |

`SERVER` = `{"type": "stdio", "command": "/bin/sh", "args": ["-c", WRAPPER, "cm-server",
<sentinel dir>, <node>, <runtime>/node_modules/context-mode/server.bundle.mjs], "env":
{"CONTEXT_MODE_DIR": <cm>, "CONTEXT_MODE_MCP_SENTINEL_DIR": <sentinel>, "CTX_FETCH_STRICT": "1",
"NODE_USE_ENV_PROXY": "1", "HTTPS_PROXY": "http://127.0.0.1:9"}}`, where `WRAPPER` is the
one-line `printf '%s' "$$" > "$1/context-mode-mcp-ready-$$" && exec "$2" "$3"` (the marker
holds the pid that `exec` hands to node).

The `state` directory is the session's; `.dk/runs/` is gitignored. Nothing is written under
`~/.claude`, `~/.npm` or `/tmp` by dkify (the server still writes its own `/tmp` marker, which
our sessions ignore).

## 6. Replay task list — `dk.pilot.replay-tasks.v1` (dk-os 012, read only)

`{schema, generated_at, ref, ref_sha, rule, tasks: [{spec, task_id, commit, base_sha,
source_run_id, ts}], substitutions}`. The harness reads it and nothing else for selection.

## 7. Replay matrix — `dk.context-mode-replay.v1` (new, `<out>/matrix.json`)

Contract: `contracts/replay.md`. One row per case × arm:
`{case_id, arm, order, outcome, gates_passed, tokens{5}, input_total, envelope_input_total,
peak_context, compactions, bailed_attempts, rereads_after[], wall_s, list_cost_usd, extensions,
load_at_start}`, plus `unrunnable[]` `{case_id, reason}`, `stop_reason`, `claude_version`,
`compact_window`, `compact_pct`, `removed[]` (kinds and counts, no paths) and `leftovers[]`.
No path of any kind. `case_id` = `<spec>/<task_id>`.

## 8. Replay records (new, `<out>/records.ndjson`)

The `dk.run.v3` lines of the replay's attempts, produced by the same projection as `export`
(contract `run-usage-export.md` §6): the replay lane's only hand-off.
