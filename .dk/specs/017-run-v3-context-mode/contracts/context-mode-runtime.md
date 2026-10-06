# Contract: the Context Mode runtime, its bootstrap command and the opt-in invocation

> **Design input for the 3.6 feature — not built here.** Since 2026-10-06 (brief "Retarget",
> D044) US-4 is out of scope for 017: it is moot on 3.0, because every rule below is a property of
> the 3.0 headless `claude -p` worker, which no pilot now uses. This file is kept so the 3.6
> feature can start from the pin and integrity (P-1), the no-scripts bootstrap (P-2, P-3), the
> isolation findings (P-4 to P-6, P-8) and the SC-004 differential snapshot method. §1's config
> key and the capability flag landed ahead of a reader (T023, T024) and are removed by T044.

> Local headless Claude runs only; forced off for dispatched executions.

## 1. Config key

```yaml
claude:
  context_file: AGENTS.md
  context_mode: false   # opt in to the pinned Context Mode for local headless Claude runs;
                        # serialized machine-wide; never for dispatched executions
```

`Field(Bool(), default=False, doc=…)` in `config/registry.py` beside `context_file`.

## 2. CLI: `dkify agents context-mode bootstrap [--check]`

| Mode | Behaviour | Exit |
|---|---|---|
| `bootstrap` | install into a fresh generation dir, rebuild `better-sqlite3`, probe it, probe the proxy, write the marker, swap the generation in atomically | 0 on a ready runtime; non-zero naming the failed step |
| `bootstrap --check` | read the marker and compare it with the current node; no network, no install | 0 ready; 1 missing or mismatched, naming the remedy |

Output (ready): one line per marker field. Never prints environment values.

Commands bootstrap runs, exactly (the P-2 test pins this list):

1. `npm ci --ignore-scripts --no-audit --no-fund`
2. `npm rebuild better-sqlite3 --ignore-scripts=false`
3. `<node> -e "new (require('better-sqlite3'))(':memory:').close()"`
4. `<node> -e <fetch probe>` with `NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9` — must fail to fetch

Never `npm install`, never `start.mjs`, never a bare `npm rebuild`.

## 3. Runtime layout

```
~/.dk/runtimes/context-mode-1.0.169-<ABI>/
├── .dkify-runtime.json          # dkd_runtime.MARKER
├── package.json                 # copied from dkify package data (exact pin)
├── package-lock.json            # copied from dkify package data (integrity of every package)
└── node_modules/context-mode/
    ├── server.bundle.mjs        # the MCP server — never start.mjs
    └── hooks/hooks.json         # rewritten per run, never used raw
```

Marker:

| Field | Type | Description |
|---|---|---|
| `version` | `"1.0.169"` | the pin |
| `lock_sha256` | hex | sha256 of the shipped `package-lock.json` |
| `node_path` | absolute path | the node every spawn uses |
| `node_version` | string | `process.version` |
| `abi` | string | `process.versions.modules` |
| `platform` | string | `<platform>-<arch>` |
| `proxy_probe` | `"ok"` | the neutraliser was honoured at bootstrap |

A run is refused (before any agent starts) when the marker is missing, any field differs from
the current node/lock, or `proxy_probe != "ok"`. Every refusal names
`dkify agents context-mode bootstrap`.

## 4. Per-run files (under `.dk/runs/<run_id>/`)

| Path | Content |
|---|---|
| `mcp.json` | `{"mcpServers": {<project .mcp.json servers>, "plugin_context-mode_context-mode": SERVER}}` |
| `claude-settings.json` | rewritten Context Mode hooks + dkify recorders |
| `cm/` | `CONTEXT_MODE_DIR` — session state; proof of load |
| `cfg/` | the hooks' `CLAUDE_CONFIG_DIR` |
| `compaction-events.jsonl` | recorder output |

`SERVER`:

```json
{"type": "stdio", "command": "<marker node_path>",
 "args": ["<runtime>/node_modules/context-mode/server.bundle.mjs"],
 "env": {"CONTEXT_MODE_DIR": "<run>/cm", "CTX_FETCH_STRICT": "1",
         "NODE_USE_ENV_PROXY": "1", "HTTPS_PROXY": "http://127.0.0.1:9"}}
```

Hook rewrite: for every command in the package's `hooks/hooks.json`, resolve
`${CLAUDE_PLUGIN_ROOT}` to the runtime's package dir, and prefix
`CLAUDE_CONFIG_DIR=<q(run/cfg)> NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9 <q(node)>`
(replacing a leading `node`). Pinned event set: `PostToolUse`, `PreCompact`, `PreToolUse`,
`UserPromptSubmit`, `SessionStart`, `Stop`. A hook outside the set, or a command without the
prefix, fails the build.

## 5. The invocation (P-7)

```
claude -p "$BODY" --output-format json --setting-sources project,local
  --mcp-config $RUN/mcp.json --strict-mcp-config --settings $RUN/claude-settings.json
  --disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade
  [--model …] [--max-budget-usd …] --dangerously-skip-permissions < /dev/null
```

`ArgvSpec.env` = `{CLAUDE_CODE_DISABLE_AUTO_MEMORY: "1", CONTEXT_MODE_DIR: "$RUN/cm",
CTX_FETCH_STRICT: "1"}`. It **never** contains `CLAUDE_CONFIG_DIR`, `NODE_USE_ENV_PROXY` or
`HTTPS_PROXY` (P-5).

With Context Mode off, the argv is 83's, plus `--settings $RUN/claude-settings.json` (recorders
only).

## 6. Refusals (`UnsupportedInvocation`, raised from `build()`)

| Condition | Message names |
|---|---|
| non-Claude agent, `context_mode=True` | the agent and `Capabilities.context_mode` |
| explicit `context_mode=True` with `run_context.execution` | "dispatched execution" |
| runtime missing / marker mismatch / proxy probe not ok | `dkify agents context-mode bootstrap` |
| `permissions.ask` in `.claude/settings.json` or `.claude/settings.local.json` | the file and the rules |

## 7. Serialization

`/tmp/dkify-context-mode.lock` via `liveness.acquire(..., wait_s=spec.timeout_s)` around
`_await_agent`. Contention → transcript `context_mode_wait {holder_run_id, holder_pid}`.
Timeout → `outcome: timeout`, `result.timeout = {"reason": "context-mode-lock", "limit_s": …}`,
`error` naming the holder; `extensions: []`, `result.context_mode = {requested: true, loaded:
false}`, `compactions: null` + `compaction_capture_unavailable`; no `context_mode_not_loaded`.
`PermissionError` on the lock → refusal naming the path.

## 8. Transcript events added

| Event | Data |
|---|---|
| `compaction_capture_unavailable` | — |
| `context_mode_wait` | `holder_run_id`, `holder_pid` |
| `context_mode_off` | `reason` (`dispatched-execution`) |
| `context_mode_not_loaded` | — |

No path, env value or tool output in any of them.
