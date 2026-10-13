# Contract: the Context Mode opt-in — `bootstrap`, `check`, `run` (R1 = A, R2 = C)

> Repo-only tooling under `scripts/context_mode/` (AD-1). Source design: 017
> `contracts/context-mode-runtime.md` §2–§4, re-shaped for 3.6's interactive session. Every rule
> below is a test (brief P-1 … P-12).

## CLI

```bash
DK=<dkify checkout>
uv run --project $DK python $DK/scripts/context_mode bootstrap     # once per machine and node ABI; the only network step
uv run --project $DK python $DK/scripts/context_mode check         # no network, no install
uv run --project $DK python $DK/scripts/context_mode run [--arm on|off] [--lanes <dk-os pilot/lanes.json>] \
    [--no-capture] -- <claude args>
```

| Command | Does | Exit |
|---|---|---|
| `bootstrap` | in a generation dir under `<dk_home()>/runtimes/`: copy the pin, then exactly (P-2) `npm ci --ignore-scripts --no-audit --no-fund --cache <gen>/.npm-cache`; `npm rebuild better-sqlite3 --ignore-scripts=false`; `<node> -e "new (require('better-sqlite3'))(':memory:').close()"`; `<node> -e <fetch probe>` under `NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9`, which must fail to fetch; **link step `link-native-dep`** (R-14): `<runtime>/node_modules/context-mode/node_modules/better-sqlite3` becomes the relative symlink `../../better-sqlite3` (refused if a non-link already sits there; install layout, `patch_sha` stays null); verify the pinned internals (R-08: 14 hooks / six events, the sentinel override in `hooks/core/mcp-ready.mjs`, the server's `context-mode-mcp-ready-` marker; R-14: `hooks/ensure-deps.mjs` still looks up `resolve(root, "node_modules", pkg)`, and `node_modules/better-sqlite3/build/Release/better_sqlite3.node` exists through the link); write the marker last; `os.replace` the generation in | 0 ready; 1 naming the failed step (the generation is removed, an older runtime is untouched) |
| `check` | read the marker; compare with the current node, lock digest and platform; `proxy_probe == "ok"` | 0 ready; 1 missing or mismatched, naming `bootstrap` |
| `run` | refuse unless `check` passes (arm `on`); write the session state (data-model §5); for `on`: start the server once through the wrapper and require an MCP `initialize` answer within 20 s (P-8), then stop it; warn on `permissions.ask` rules (P-7); exec `claude --session-id <uuid> --mcp-config <state>/mcp.json --settings <state>/settings.json <claude args>`; after `claude` exits, run `run_usage capture --session <uuid>` (unless `--no-capture`) | `claude`'s exit code; 2 on a refusal before Claude starts |

`run` without `--arm` reads `flip.on_from` from `--lanes` (off before that date, on from it);
neither → refused, naming both (clarification 2026-10-06). `--resume` and every other Claude
argument pass through after `--`; a resumed session reuses its state directory.

**Producer version** (dkify-ops T067): `dk.run.v3` carries no dkify version, so `dkify ops run-sync` stamps the version of the dkify it dispatches with. When the records come from a dkify that is not the installed one (this branch's checkout or a worktree venv), pass `--producer-version <semver>` to `run-sync`, set to the version of the dkify that ran `run_usage export`: `uv run --project <dkify checkout> python -c 'import dkify; print(dkify.__version__)'` (pyproject's version; `3.7.2` on this branch since its port to 3.7.2).

## Claude's environment (P-5, clarification 2026-10-06)

`run` adds exactly `CONTEXT_MODE_DIR=<state>/cm`, `CTX_FETCH_STRICT=1` and `DKIFY_VERSION=<major.minor>`
of the dkify running the launcher (X-G: the router's override, so the session's `dkify` is the launcher's
own line; `3.7` since the port to 3.7.2, when Philipp moved every `config.toml` project to 3.7.2 on
2026-10-08 and 3.6.4 stopped being the line these projects run). It removes `CLAUDE_CONFIG_DIR`,
`NODE_USE_ENV_PROXY`, `HTTPS_PROXY` and `CONTEXT_MODE_MCP_SENTINEL_DIR` if inherited. `TMPDIR` is
not overridden (P-10).

## `mcp.json` (`on`)

`{"mcpServers": {"plugin_context-mode_context-mode": SERVER}}`, `SERVER` as in data-model §5:
the server is `<marker node> <runtime>/node_modules/context-mode/server.bundle.mjs` (never
`start.mjs`, P-3), started through the one-line marker wrapper (R1 = A), with
`CONTEXT_MODE_DIR`, `CONTEXT_MODE_MCP_SENTINEL_DIR`, `CTX_FETCH_STRICT=1`,
`NODE_USE_ENV_PROXY=1`, `HTTPS_PROXY=http://127.0.0.1:9`, and the npm triple `npm_config_cache=<state>/npm-cache`, `npm_config_offline=true`, `npm_config_update_notifier=false` (R-14). `off`: `{"mcpServers": {}}`.

## `settings.json` (`on`)

- **Hooks (P-4)**: every command of the runtime's `hooks/hooks.json`, `${CLAUDE_PLUGIN_ROOT}`
  resolved to the runtime's package dir, a leading `node` replaced by the marker's node, and the
  prefix `CLAUDE_CONFIG_DIR=<state>/cfg CONTEXT_MODE_MCP_SENTINEL_DIR=<state>/sentinel
  NODE_USE_ENV_PROXY=1 HTTPS_PROXY=http://127.0.0.1:9 npm_config_cache=<state>/npm-cache npm_config_offline=true npm_config_update_notifier=false` (the npm triple, R-14; Claude's own environment does not get it), every part `shlex.quote`d, and a command without all seven assignments fails the build. Exactly 14
  commands over `PostToolUse` 1, `PreCompact` 1, `PreToolUse` 9, `UserPromptSubmit` 1,
  `SessionStart` 1, `Stop` 1; anything else fails the build (and `bootstrap`).
- **Deny (P-6)**: `permissions.deny` = `["mcp__plugin_context-mode_context-mode__ctx_upgrade"]`.
- **Guard parity (P-11)**: `PreToolUse` and `PostToolUse` entries with matcher
  `mcp__plugin_context-mode_context-mode__ctx_(execute|execute_file|batch_execute)` calling
  `<context.hook_bin()> hook plan-gate` and `… hook tag-gate`. They live only in this per-session
  file: `dkify sync` would strip a `dkify hook` entry from the project's settings (`OWN_HOOK`).

`off`: `{}` (the interactive `off` arm is a plain session started through the same launcher, so
its attempts are stamped `context_mode: {requested: false, loaded: false}` honestly).

## What core judges (FR-022)

`hooks.is_shell(payload)` is also true when `tool_input.language == "shell"` or
`tool_input.commands` is a list; `hooks.edited_paths` also feeds `tool_input.code` (shell
language) and each `commands[].command` to `shell_targets`, and does not treat a read target
(`ctx_execute_file`'s `path`, when `code` is present) as an edited path. The `shell_targets` rule
table and the OMP parity table are unchanged.

## Safety the tests hold

P-1 the lockfile pins `context-mode` 1.0.169 with the integrity; P-2 the command list (never
`npm install`, `start.mjs`, or a bare `npm rebuild`); P-3/P-5/P-6 golden `mcp.json`,
`settings.json`, argv and environment; P-4 the 14-command set with a planted un-prefixed command
and a planted 15th; P-7 the warning; P-8 a fake server that never answers `initialize` → refused;
P-9 the cohort fixtures; P-10 every generated path under the project's `.dk/runs/` or
`<dk_home()>`, none under the home directory; P-11 recorded payloads of the three tools; P-12
no `node_modules/context-mode` or `context-mode-*.tgz` among tracked or untracked files, and
nothing outside `src/dkify` in the wheel.

## Upstream issue text (R1 = A; drafted for Philipp to file on `mksglu/context-mode`, never filed by an agent)

> **Title**: Honour `CONTEXT_MODE_MCP_SENTINEL_DIR` in the server, and document it
>
> `hooks/core/mcp-ready.mjs` lets the hooks scan a directory other than `/tmp` through
> `CONTEXT_MODE_MCP_SENTINEL_DIR` (documented there as a test override), but `server.bundle.mjs`
> always writes `/tmp/context-mode-mcp-ready-<pid>` (1.0.169). With several Claude Code sessions
> on one machine, every session's hooks see every session's marker, so a session whose own server
> has died keeps being redirected to `ctx_*` tools it does not have for as long as any other
> session's server lives (the stuck-agent case of #230). We currently isolate sessions by starting
> the server through a wrapper that writes a marker into a per-session directory and pointing the
> hooks at it. Asks: (1) make the variable a documented, supported setting; (2) have the server
> write (and refresh, and remove) its marker in `sentinelDir()` rather than a hard-coded `/tmp`, so
> one variable isolates both sides; (3) optionally, apply the readiness guard to the `Agent`
> routing branch, which today appends the routing block even when no server is up.
