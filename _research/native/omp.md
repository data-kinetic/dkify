# OMP (oh-my-pi) — research for dkify v3

Researched 2026-09-28. Sources: https://omp.sh/ , https://github.com/can1357/oh-my-pi (README + `docs/*.md`, fetched raw from `main`), and the locally installed package source at `~/.bun/install/global/node_modules/@oh-my-pi/pi-coding-agent/src` (v18.4.2). Docs mirror saved at `scratchpad/lazarus/ompdocs/`. Doc URLs below are of the form `https://github.com/can1357/oh-my-pi/blob/main/docs/<file>.md`.

Tags: **[doc]** stated in docs, **[src]** read in installed source, **[local]** observed on this machine, **unverified** = neither.

## Local check (read-only)

- `command -v omp` → `/Users/nick/.bun/bin/omp` → symlink to `@oh-my-pi/pi-coding-agent/dist/cli.js` (Bun global install). [local]
- `omp --version` → `omp/18.4.2`. [local]
- `~/.omp/` exists: `agent/` (config.yml, agent.db, models.db, sessions/…), `cache/`, `logs/`, `natives/`, `run/`. No `~/.config/omp`. No user skills/commands/agents/hooks/extensions dirs. [local]
- `~/.omp/agent/config.yml`: `modelRoles: {default: openrouter/~deepseek/deepseek-pro-latest, web: web/parallel}`, `setupVersion: 2`. [local]
- No `.omp/` in the dkify repo. [local]
- `cd dkify && omp read skill://dk-specify` returned dkify's `.claude/skills/dk-specify/SKILL.md` — OMP already discovers dkify's Claude skill surface with no changes. [local]
- The `--help` exit code was 1 (the help printed normally). [local]

## 1. What it is

- "A coding agent with the IDE wired in." Built by **Stencil Labs, Inc.** (https://stencil.so), maintainer **can1357**. It is a **fork of Pi** (`badlogic/pi-mono`, by Mario Zechner, who is listed as a contributor), "rewritten as a coding-first surface". It is not an opencode or Claude Code fork. [doc: README; package.json author/contributors]
- Language: TypeScript on **Bun** (≥1.3.14), plus ~80k lines of Rust natives (`pi-natives`: in-process ripgrep/glob, the brush shell, PTY, isolation PAL). **MIT** licence; the brush-derived builtins keep their upstream licence. [doc: README]
- Install: `curl -fsSL https://omp.sh/install | sh`; `brew install can1357/tap/omp`; `bun install -g @oh-my-pi/pi-coding-agent` (the README calls this "recommended"); Nix flake; Windows `irm https://omp.sh/install.ps1 | iex`; `mise use -g github:can1357/oh-my-pi`. [doc: README]
- Maturity: v18.4.2. The repo was created 2025-12-31 and shows ~33.6k stars, 3.6k forks and ~3.2k open issues (gh api). Three releases on 2026-09-28 alone (v18.4.0/.1/.2), so the cadence is very high. The feature set is broad (31 tools, LSP, DAP, advisor, collab, ACP) and the surface churns fast. **Pin versions.** [gh api, CHANGELOG]

## 2. Context files — `docs/context-files.md`

- Native: `~/.omp/agent/AGENTS.md` (user), and `<nearest non-empty .omp/>/AGENTS.md` (project; the walk stops at the first non-empty `.omp/`). `RULES.md` in the same locations is a **sticky always-apply rule**, carried on every request and surviving compaction. [doc]
- Foreign files are read too. Standalone `AGENTS.md` and standalone `CLAUDE.md` are walked up from cwd to the repo root (the `agents-md` / `claude-md` providers, priority 10). The other providers read only the cwd: `.claude/CLAUDE.md`, `.gemini/GEMINI.md`, `.github/copilot-instructions.md`. `.agent(s)/AGENTS.md` walks up. `~/.codex/AGENTS.md` is user scope only. [doc]
- Dedup:
  - Only one user-scope file survives, and native wins.
  - One project file survives per directory depth, chosen by the highest provider priority (native 100 > claude 80 > agents/codex 70 > gemini 60 > opencode 55 > github 30 > agents-md 10 = claude-md 10).
  - Files at different depths all load, farthest first.
  - Byte-identical files collapse into one. [doc]
- **At depth 0, `AGENTS.md` beats a standalone `CLAUDE.md`.** They tie on priority, and `agents-md` is registered first (`discovery/index.ts` import order). [src; the tie-break by registration order is documented for other capabilities]
- `@path` imports are expanded, up to 5 hops, relative to the importing file. dkify's `CLAUDE.md` → `@AGENTS.md` pattern therefore works. [doc]
- Everything is injected in `<repo-rules>` inside a trailing `<project-context>` system block. Deeper `AGENTS.md` files show up only as pointers (`<dir-context>`). [doc]
- To disable sources, use `disabledProviders: [claude, …]` (drops the whole provider, including its skills, commands and MCP) or `disabledExtensions: [context-file:project:CLAUDE.md]`. [doc]

## 3. Skills / commands / prompts / extensions

**Skills** — `docs/skills.md`

- Format: `<root>/skills/<name>/SKILL.md` with frontmatter `name`, `description`, `globs`, `alwaysApply`, `hide`, `disable-model-invocation`. Only one level of nesting is scanned. [doc]
- Provider precedence, where the first name wins:
  1. native `.omp/skills` (walks up from cwd) and `~/.omp/agent/skills`, priority 100
  2. `omp-plugins`, priority 90
  3. `claude` — `.claude/skills` (walks up); `~/.claude/skills` only when opted in — priority 80
  4. `claude-plugins`, `agents` (`.agent(s)/skills`, walks up plus home) and `codex` (`.codex/skills`, `~/.codex/skills`), priority 70
  5. `opencode`, priority 55
  6. `github` (`.github/skills`), priority 30
  7. managed auto-learn skills, priority 5
- `skills.customDirectories` overrides a skill of the same name from a default provider. [doc]
- Within the native provider, project and user skills are both scanned "closest first". Whether a project skill overrides a user skill by name: the code order puts ancestors first → **project wins** [src builtin.ts:288-301; the explicit precedence statement is unverified].
- Invocation:
  - Skill metadata goes into the system prompt, and the model reads the body on demand via `skill://name`.
  - `/skill:<name> [args]` exists when `skills.enableSkillCommands` is on.
  - Subagent frontmatter `autoloadSkills` injects skills into a subagent. [doc]
- There is a Skillshare registry: `omp skill …` (skills.omp.sh). [local --help]

**Slash commands** — `docs/slash-command-internals.md`

- Markdown files `commands/*.md`. [doc]
- Native: project `<cwd>/.omp/commands/*.md` (**cwd only, no walk-up**) and user `~/.omp/agent/commands/*.md`. **Project beats user** for native commands. [doc]
- Also read:
  - `.claude/commands/**/*.md`, recursive, with `ns:name` aliases. Project is cwd-only; user needs opt-in. Note that inside the Claude provider, *user beats project*.
  - `.codex/commands`
  - `.agent(s)/commands`, walks up
  - `.opencode/commands`
  - plugin `commands/` directories, namespaced `<plugin>:<cmd>`. [doc]
- Dedup is by name, first wins, in provider-priority order (native 100 > omp-plugins 90 > claude 80 > claude-plugins/agents/codex 70 > opencode 55). Built-in names are reserved. [doc]
- Expansion:
  - Placeholders: `$1`, `$@`, `$@[s:l]`, `$ARGUMENTS`.
  - **The body is then run through Handlebars** (`prompt.render`, `strict:false`), so a literal `{{…}}` in a command body is consumed. dkify's `templates/commands/*.md` currently contain no `{{`. [doc + src pi-utils/prompt.ts]
  - If no placeholder is used, the arguments are appended. [doc]
- No file watcher. `/reload-plugins` or a new session picks up changes. [doc]

**Other surfaces**

- Other native directories: `.omp/prompts/*.md` (prompt templates), `.omp/rules/*.{md,mdc}` (rules with globs, readable as `rule://`), TTSR stream rules (regex-triggered mid-stream injection), `.omp/instructions/`, `.omp/tools/`, `SYSTEM.md` / `APPEND_SYSTEM.md`. [doc: config-usage.md]
- Extensions: TypeScript modules in `.omp/extensions/` or `~/.omp/agent/extensions/`, or packages declaring `package.json#omp.extensions`, or `-e <path>`. From one module they can register tools, commands, shortcuts, flags, providers, renderers and event handlers. [doc: extensions.md, extension-loading.md]

## 4. Hooks / lifecycle — `docs/hooks.md`, `docs/extensions.md`

- Hooks and extensions share one event bus. A hook is a default-exported `(pi) => void` factory in **`.omp/hooks/pre/*.ts|js` or `.omp/hooks/post/*.ts|js`** (user: `~/.omp/agent/hooks/{pre,post}/`). A file placed directly in `hooks/` is silently ignored. [doc]
- **Only JS/TS runs.** Shell hooks are not supported:
  - `.claude/hooks/{pre,post}/*.sh` are discovered, but only `.ts`/`.js` factories are loaded.
  - Claude Code `settings.json` `hooks` (PreToolUse etc.) are **not executed**. The source has no `PreToolUse` reference and no `hooks.json` reader; `.claude/settings.json` is parsed as a settings capability only. [doc + src; that it is absent is inferred from grep, and it is not stated in the docs]
- **Blocking a tool call:**
  - `pi.on("tool_call", (e, ctx) => ({ block: true, reason }))` blocks the call. It fires before execution and before the approval gate. It can also rewrite `input` or add `additionalContext`.
  - **A handler that throws blocks too (fail-closed).** The first block short-circuits.
  - Edit tools to match: `edit`, `write`, `ast_edit` (the exact string for ast-edit is unverified), plus `bash`.
  - This is a direct fit for plan-before-edit. [doc]
- **After edits:** `tool_result` (post, middleware-style) can patch content, details or `isError`. `tool_execution_end` is for observation. **`session_stop`** can return `{decision:"block", reason}` to refuse completion until a check passes, or `{continue:true, additionalContext}` (capped at 8). It fires only in the main session, never in subagents. [doc]
- **Session start:**
  - The `session_start` event exists; `pi.sendMessage` can be used there. Calling it during *load* throws. [doc]
  - `before_agent_start` can return `{message, systemPrompt[]}` per user prompt. The first message wins; system prompts chain. It must tolerate re-entry. [doc]
  - The static alternative: `RULES.md` (sticky) or `.omp/AGENTS.md`.
- **Other events:** `input`, `context` (rewrite messages per call), `before_provider_request`, `turn_*`, `session_before_compact`/`session.compacting`, `before_subagent_spawn` (can set the model or block — good for lanes), `resources_discover`, MCP notifications. [doc]
- **Headless:** in `-p`, `--mode json` and `rpc --no-ui`, extensions still run with `ctx.hasUI=false`, and dialogs return their defaults (`confirm` → false). [doc]
- **Subagents:** they re-bind the parent's preloaded extensions, so guards should apply to children. The exception is agents with a restricted tool list (`restrictToolNames` → `preloadedExtensionPaths: []`). [src task/executor.ts:3964; partially verified]

## 5. Subagents, parallelism, headless, RPC/SDK

**The `task` tool** — `docs/tools/task.md`

- Spawns subagents as a batch `{context, tasks:[{name, agent, task, solutionSpace, outputSchema, isolated}]}` or as a single task.
- Runs async by default when `async.enabled` is set. Concurrency is bounded by `task.maxConcurrency`. Recursion is limited by `task.maxRecursionDepth`.
- Results are typed through the `yield` tool plus `outputSchema`. Full output is stored at `agent://<id>`.
- **Isolation** (`task.isolation.enabled`):
  - Needs a git repo.
  - Backends: auto/apfs/btrfs/zfs/reflink/overlayfs/projfs/block-clone/rcopy.
  - Merge is either patch mode or branch mode (`omp/task/<id>`, cherry-picked back, with the parent stashed during the merge).
- Peers can message each other over "IRC" (`write agent://<id>`).
- Agent Hub is on `Alt+A`. `omp worktree` add/list/clear is a CLI subcommand. [doc, local --help]

**Custom agents** — `docs/task-agent-discovery.md`

- Files: `.omp/agents/*.md` (project) or `~/.omp/agent/agents/*.md` (user). Frontmatter: `name`, `description`, `tools`, `spawns`, `model` (a list, or a role alias `@role`), `thinking`, `output`, `blocking`, `autoloadSkills`, `prewalk`, `advisor`.
- Precedence: project > user > extension packages > Claude marketplace plugin agents > bundled (`scout`, `reviewer`, `security-reviewer`, `task`, `sonic`).
- **`.claude/agents`, `.codex/agents` and `.gemini/agents` are skipped.** [doc]

**Headless and machine interfaces**

- `omp -p "…"` runs a prompt and exits. `--mode json` gives a structured JSON event stream. `--max-time`, `--no-session`, `--auto-approve` and `--approval-mode` are available. [doc cli-reference.md, local --help]
- `--mode rpc` is newline-delimited JSON over stdio, protocol v1, with a ready frame, commands, events, extension-UI requests and host-tool sub-protocols. `rpc-ui` is also available. [doc rpc.md]
- There is also `omp acp`.
- SDK: `createAgentSession`, `SessionManager`, `ModelRegistry` from `@oh-my-pi/pi-coding-agent`. [doc sdk.md]
- `--from-claude` / `--from-codex` import sessions. [local --help]

## 6. Config, models, MCP, distribution

**Config** — `docs/settings.md`

- Layers, from highest precedence down:
  1. per-setting env vars
  2. runtime flags (`--model`, `--smol`, `--slow`, `--plan`, …)
  3. `--config` overlay(s)
  4. project `<cwd>/.omp/settings.json` then `.omp/config.yml`, plus foreign provider settings
  5. global `~/.omp/agent/config.yml`
- **Objects deep-merge; arrays and scalars are replaced wholesale.** Only `enabledModels` and `disabledProviders` accept path-scoped entries.
- Profiles (`--profile`/`OMP_PROFILE`) relocate the user base to `~/.omp/profiles/<n>/agent`.
- `PI_CODING_AGENT_DIR` relocates the agent dir. [doc]

**Models** — `docs/models.md`

- `models.yml` defines providers; there are 60+ built in, plus custom OpenAI/Anthropic-compatible ones.
- `modelRoles` in config.yml:
  - Built-in roles: `default`, `smol`, `slow`, `vision`, `plan`, `commit`, `tiny`, `memory`, `task`, `advisor`, plus `image`, `web`, `speech`, `dictation`, `judge`.
  - **Custom roles are allowed** (for example `modelRoles.review`, referenced as `model: "@review"` in agent frontmatter).
  - A thinking suffix such as `:high` is allowed. `modelRoleStorage: project` writes roles to the project config.
- `before_subagent_spawn` can reroute models programmatically. [doc]

**MCP** — `docs/mcp-config.md`

- Native: `.omp/mcp.json` and `~/.omp/agent/mcp.json`, plus root `mcp.json`/`.mcp.json` as fallbacks.
- It also imports Claude (`~/.claude.json`, `.claude/.mcp.json`, `.claude/mcp.json`), Codex (`config.toml [mcp_servers]`), Gemini, OpenCode, Cursor, Windsurf and VS Code.
- A project entry shadows a user entry of the same name. There is a `/mcp add` command. [doc]

**Distribution** — `docs/marketplace.md`

- Marketplaces use **Claude Code's registry format**: `.omp-plugin/marketplace.json` or the `.claude-plugin/marketplace.json` fallback.
- Plugins can carry skills, commands, agents, rules, hooks, tools, MCP and LSP.
- Install with `omp plugin install [--scope user|project] name@market`. Project scope shadows user scope.
- It also reads `~/.claude/plugins/installed_plugins.json`.
- npm extension packages via `omp install` / `omp plugin link`.
- Newly installed hooks or extensions need a session restart. [doc]

## 7. Compatibility with Claude Code / Codex assets

| Asset | OMP behaviour |
|---|---|
| `AGENTS.md` (standalone, walk-up) | yes, context |
| `CLAUDE.md` (standalone, walk-up), `.claude/CLAUDE.md` (cwd) | yes, context; `@imports` expanded |
| `.claude/skills/*/SKILL.md` | yes (project walk-up by default; `~/.claude` opt-in) — **verified locally** |
| `.claude/commands/**/*.md` | yes (project cwd; user opt-in) |
| `.agents/skills`, `.agents/commands`, `.agents/AGENTS.md` | yes (walk-up) |
| `.codex/skills`, `.codex/commands`, `~/.codex/AGENTS.md`, `.codex/config.toml` MCP | yes |
| `.claude/settings.json` hooks / Claude plugin `hooks.json` | **no** (not executed) |
| `.claude/hooks/{pre,post}/*.ts` | yes (only TS/JS factories in OMP's API, not Claude's shell protocol) |
| `.claude/agents/*.md`, `.codex/agents` | **no** (explicitly skipped) |
| Claude plugin marketplaces / installed Claude plugins | yes (skills, commands, agents, MCP) |
| `.mcp.json`, `.claude/.mcp.json` | yes |

Foreign *user-level* dirs (`~/.claude`) are opt-in through `enabledProviders` or the legacy `skills.enableClaudeUser` / `commands.enableClaudeUser` toggles. Foreign *project* dirs load by default. [doc + src claude.ts:48-68]

## Recommended dkify → OMP mapping

**Principle.** OMP already consumes most of what dkify renders for Claude and Codex. The native `omp` renderer should therefore add only three things: what OMP cannot get from those foreign surfaces (hooks and subagents), what it would get wrong (precedence), and what would otherwise load twice (duplicates). Everything else rides existing files.

1. **Context brief (static).** Keep `AGENTS.md` as the single source; OMP reads it with walk-up and `@imports`. Do not write `.omp/AGENTS.md`. A native file there would shadow AGENTS.md at depth 0, and a non-empty `.omp/` also becomes the nearest-native root. Put the principle-tag table and attribution rule in **`.omp/RULES.md`** (sticky, compaction-proof). That is the best home for dkify's hard constraints.

2. **Commands.** Render canonical bodies as **skills** in `.omp/skills/dk-*/SKILL.md` (native, priority 100, walk-up, `description` required). Alternatively, rely on the existing `.claude/skills` or `.agents/skills`, which already resolve. Do not ship both `.omp/skills` and `.claude/skills` with divergent content; the dedup is silent. If you want literal `/dk-specify`, add `.omp/commands/dk-*.md`.
   - That directory is cwd-only, so it breaks when OMP is launched from a subdirectory. Also escape `{{` (Handlebars).
   - Recommendation: skills are native; commands are optional sugar.

3. **Central install plus overrides.**
   - User: `~/.omp/agent/{skills,commands,extensions,agents}`.
   - Project: `.omp/…`, which wins by name for skills, commands and agents.
   - Profiles (`--profile dkify`) can isolate a central install.
   - dkify's own `.dk/overrides/commands/` stays upstream of rendering.

4. **Guard hooks — native, strongest fit.** Ship one TS extension in `.omp/extensions/dkify/` (or a `pre/` hook) that:
   - on `tool_call` for `edit|write|ast_edit` (and `bash` with write patterns), returns `{block:true, reason}` when no plan file exists. It fails closed when a handler throws. This is plan-before-edit.
   - on `tool_result` for edit tools, runs the tag checks via `pi.exec` and appends the findings.
   - on `session_stop`, returns `{decision:"block"}` while `[FROZN]`/`[NOHRN]` checks fail. This is stronger than Claude's post-edit hook, but main-session only.
   - on `session_start` / `before_agent_start`, injects the dynamic status brief (`dkify status`) as a message.

   Constraints:
   - This needs a Bun/TS runtime file, not bash. Keep it thin by shelling out to the `dkify` CLI for all logic.
   - Claude's `settings.json` hooks will **not** fire under OMP, so the existing `.claude/hooks/plan-before-edit.sh` gives no protection there.

5. **Swarm.** Two options:
   - Native: define `.omp/agents/dk-worker.md` (frontmatter `model: "@dk-worker"`, `output` schema, `autoloadSkills: [dk-implement]`). The lead uses `task` with `isolated: true` and `task.isolation.enabled` in `.omp/config.yml`, merging in branch mode.
   - Parity route: keep dkify's own worktree orchestrator and drive workers as `omp -p --mode json` (or `--mode rpc`) processes with `--cwd <worktree>`.

   Recommendation: use the headless route for dkify-managed swarms, because it gives deterministic merges and the same code path as Claude and Codex. Expose the native agent file for in-session fan-out. `.claude/agents` is ignored, so an `.omp/agents` render is required for native use.

6. **Model lanes.** Map dkify lanes to **custom `modelRoles`** in `.omp/config.yml`, for example `modelRoles: {dk-cheap: …, dk-strong: …}`, and reference them as `@dk-strong` in agent frontmatter and `--model @dk-strong` on the CLI. Remember that arrays are replaced wholesale across layers. `before_subagent_spawn` in the extension can enforce the lane from `[model:]` markers.

7. **MCP.** dkify's MCP server can be declared in `.mcp.json` or `.omp/mcp.json`. OMP already imports `.claude/.mcp.json` and `.codex/config.toml`.

8. **Fallbacks.** If the extension is not installed, the plan-before-edit and tag gates fall back to AGENTS.md prose plus CI (the same posture as goose/codex today).

**Risks**
- Very high release churn (several releases a day): pin `omp` in `dkify doctor`.
- The Claude-provider duplicate-skill shadowing is silent.
- Handlebars processes command bodies.
- Extension API names (`session_stop`, `before_agent_start` semantics) are recent. Add a fixture test against a pinned version.
