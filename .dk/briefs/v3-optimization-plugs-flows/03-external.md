# External practice: plugins, marketplaces, skills, and harness templates (research for the dkify v3 proposal)

Researched 2026-09-26 against live docs and source (the `gh api` reads were of current `main`). Every claim cites a URL. Where a claim comes from reading source code rather than docs, the file path is given. "Observed" means I read it in the repo or source; "reported" means it comes from a secondary source that I did not verify.

---

## 0. Headline findings (read this first)

1. **`.claude-plugin/marketplace.json` has become the de facto cross-agent marketplace index.** Claude Code reads it natively. The following also read it:
   - **Codex**, from source: `MARKETPLACE_MANIFEST_RELATIVE_PATHS = [".agents/plugins/marketplace.json", ".agents/plugins/api_marketplace.json", ".claude-plugin/marketplace.json", ".cursor-plugin/marketplace.json"]` in `codex-rs/core-plugins/src/marketplace.rs`.
   - **Qwen Code** (`packages/core/src/extension/marketplace.ts` loads "a Claude-format marketplace config").
   - **VS Code agent plugins** (its default marketplaces include `anthropics/claude-code`, and it reads `.claude/settings.json` `extraKnownMarketplaces`/`enabledPlugins`).
   - **Devin** falls back to `.claude-plugin/plugin.json`.

   **This contradicts the proposal's §4b statement** that "Codex reading `.claude-plugin/marketplace.json` is not documented." It is documented as "legacy-compatible" at https://developers.openai.com/plugins/build/plugins and implemented in source. It also argues for generating the Claude marketplace file in **3.2, not 3.3**.
2. **Codex now has a full plugin marketplace.** The Codex docs call `.codex-plugin/plugin.json` a "compatibility manifest" and say new packages should use a root `plugin.json` with the Agent Plugins schema. Codex also has `codex plugin marketplace add owner/repo [--ref] [--sparse]`, repo (`.agents/plugins/marketplace.json`) and personal (`~/.agents/plugins/marketplace.json`) catalogs, and a cache at `~/.codex/plugins/cache/<mkt>/<plugin>/<version>/`. Sources: https://developers.openai.com/codex/plugins/build and https://developers.openai.com/plugins/build/plugins.
3. **"Agent Plugins 1.0" is real, but Anthropic is not part of it.** Spec repo: https://github.com/agentplugins/agent-plugins-spec (1.0.0 published; 1.1.0 working draft). The TSC is Amazon, Cursor, Microsoft, OpenAI and Vercel (MAINTAINERS.md), and the project is **not under AAIF**. It is self-chartered, and no vendor may hold a majority. It standardises only root `plugin.json` + `skills/` + `mcp.json` + reverse-DNS extension dirs. Claude Code keeps `.claude-plugin/plugin.json`.
   - **Proposal §2 is imprecise here.** It says "Anthropic, OpenAI (Codex), Cursor, VS Code and Gemini now all use 'plugin'… and Agent Plugins 1.0 standardises that." Neither Anthropic nor Google is a party to Agent Plugins, and Gemini says "extension", not "plugin".
   - The vocabulary argument for "plugin" still holds.
4. **Skill-name rule conflicts with the `<name>.<verb>` namespace.** The Agent Skills spec requires `name` to be `[a-z0-9-]`, 1–64 characters, and to match the directory name (https://agentskills.io/specification). opencode enforces `^[a-z0-9]+(-[a-z0-9]+)*$` (https://opencode.ai/docs/skills/), and Agent Plugins requires Agent-Skills-conformant skills (spec §7.1). **Rendering `dataset.onboard` as a skill directory or name is non-conformant**, and some agents will skip it.
   - dkify already moved core renders from `dk.*` to `dk-*`: the rendered `.claude/skills/` in this workspace is `dk-specify`, and the proposal itself calls `dk.*` "pre-2.5.1".
   - Recommendation: the skill directory and `name` should be `<name>-<verb>`. Keep `<name>.<verb>` only as the dkify command ID (ledger and contract), or drop it.
   - In native Claude and Codex plugin installs, the agent adds its own `plugin:skill` namespace.
5. **Agents are converging on `.agents/skills/`.** Codex, Gemini CLI, Cursor, opencode and goose read it. Claude Code does not: it reads only `.claude/skills/` and plugin skills. Cursor also reads `.claude/skills` and `.codex/skills` as legacy locations, and opencode reads `.claude/skills` as well.
   - This creates a **duplicate-load pitfall**: writing the same skill to `.claude/skills` + `.agents/skills` + `.codex/skills` makes Cursor and opencode list it two or three times.
6. **Gemini CLI is the outlier for monorepo marketplaces.** `gemini-extension.json` must be "in the absolute root of the repository or the release archive". Install takes a git URL or local path with `--ref`, and has no subdirectory option. It does not read `.claude-plugin/*` or Agent Plugins manifests: a source search of `google-gemini/gemini-cli` for "claude-plugin" and "agent-plugins.org" returned nothing. Source: https://github.com/google-gemini/gemini-cli/blob/main/docs/extensions/releasing.md.
7. **Precedents for one repo that is natively installable in many agents:**
   - `obra/superpowers` ships `.claude-plugin/`, `.codex-plugin/`, `.cursor-plugin/`, `.devin-plugin/`, `gemini-extension.json`, `.opencode/` and more. One `skills/` tree is shared, and a `.version-bump.json` keeps 11 version fields in sync.
   - `bmad-code-org/bmad-plugins` has **both** `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json` over one `plugins/<name>/` tree, and is added by `/plugin marketplace add` and `codex plugin marketplace add` alike.
   - `github/spec-kit` now has an extension/preset/bundle catalog system. It is structurally the closest analogue to dkify plugins and harnesses (§4).

---

## 1. Claude Code plugins and marketplaces

Docs: https://code.claude.com/docs/en/plugins-reference (manifest), https://code.claude.com/docs/en/plugins/marketplace-reference, https://code.claude.com/docs/en/plugins/host-marketplace, https://code.claude.com/docs/en/plugins/dependencies, https://code.claude.com/docs/en/plugins/org

### 1.1 `.claude-plugin/plugin.json`

- **Optional manifest.** Without it, Claude Code loads the standard layout. `name` is the only required key: kebab-case, with no spaces, `@`, `:` or `/`.
- **Top-level keys:** `$schema, name, displayName, version, description, author{name,email,url}, homepage, repository, license, keywords, metadata (free-form, unread), defaultEnabled, dependencies, settings (only agent, subagentStatusLine), userConfig, channels, skills, commands, agents, hooks, mcpServers, lspServers, outputStyles, workflows, experimental{themes,monitors,evals}`.
- **Validation:** unknown top-level keys are stripped with a warning. Unknown keys inside `userConfig`/`channels`/`lspServers`/`monitors` are errors. `claude plugin validate [--strict]` is authoritative.
- **`version`** is not semver-checked. Setting it pins users until it changes. If you omit it, the git commit SHA is used. Don't set it in both `plugin.json` and the marketplace entry: `plugin.json` wins, and validate warns.
- **`userConfig`** option fields: `type (string|number|boolean|directory|file), title, description, required, default, options, multiple, sensitive (→ secure storage), min/max`.
- **Environment variables:** `${CLAUDE_PLUGIN_ROOT}`, `${CLAUDE_PLUGIN_DATA}` (`~/.claude/plugins/data/<id>/`, which survives updates) and `${CLAUDE_PROJECT_DIR}`.

Standard layout (defaults):

```
plugin/
├── .claude-plugin/plugin.json   # only file inside .claude-plugin/
├── skills/<name>/SKILL.md       # preferred
├── commands/*.md                # legacy flat commands
├── agents/*.md
├── hooks/hooks.json
├── .mcp.json
├── .lsp.json                    # LSP: yes, supported (command, extensionToLanguage required)
├── output-styles/  workflows/  themes/  monitors/monitors.json
├── bin/                         # on Bash PATH while enabled; REJECTED by claude.ai org sync
└── settings.json
```

A `CLAUDE.md` at the plugin root is **not** loaded, and validate warns about it. Instructions must live in skills or hooks. This matters for harness `RULES.md` (§7).

Namespacing: every component is `plugin-name:component` (e.g. `/deploy-tools:status`). Source: https://code.claude.com/docs/en/skills.

### 1.2 `.claude-plugin/marketplace.json`

- **Required:** `name`, `owner{name,email?,url?}`, `plugins[]`.
- **Optional:** `$schema, description, version, metadata.{description,version,pluginRoot}, forceRemoveDeletedPlugins, allowCrossMarketplaceDependenciesOn[], renames{old: new|null}` (append-only history).
- **Plugin entry:** `name`, `source` (required), `description, version, category, tags, strict (default true), relevance, dependencies, defaultEnabled, displayName, metadata, headers, headersHelper`. An entry also accepts every `plugin.json` field. With `strict:false` and no `plugin.json`, the entry is the manifest.

Plugin source types (verbatim from the reference):

| Type | Fields |
|---|---|
| relative path | `"./plugins/x"` (no `..`; bare names under `metadata.pluginRoot`) |
| `github` | `repo, ref, sha` |
| `url` | `url, ref, sha` (any git host) |
| `git-subdir` | `url, path, ref, sha` (sparse partial clone) |
| `npm` | `package, version, registry` |
| `archive` | `url, sha256` (HTTPS zip) |
| `command` | `command, timeout, mode` |

Pinning: `ref` is a branch or tag, and `sha` is a full 40-character SHA. When both are set, `sha` wins, even if the tag is later deleted.

The official directory pins externals exactly this way:

```json
{ "name": "42crunch-api-security-testing", "category": "security",
  "source": { "source": "git-subdir", "url": "https://github.com/42Crunch-AI/claude-plugins.git",
              "path": "plugins/api-security-testing", "ref": "v1.5.5",
              "sha": "faf5305385de8afed9468904e8639be737aff39e" } }
```

Reserved marketplace names: official names, names that imitate them, names containing non-ASCII, `npm/pip/uv/cargo/github/gh`, and anything starting `claudeai-`.

Constraints that matter for a multi-audience catalog:

- A user registers only **one marketplace per `name`**.
- "Entries carry no audience field, and every user who adds the marketplace sees the whole catalog. **Host separate marketplaces for separate audiences.**" (host-marketplace). This **confirms the proposal's one-visibility-per-repo rule.**

### 1.3 Versioning and tags

- **Release tag convention:** `<plugin-name>--v<version>`, created by `claude plugin tag [--push] [--dry-run]`. The command validates the plugin, checks that `plugin.json` and the marketplace entry agree, requires a clean tree, and refuses an existing tag.
- **Resolution:** dependency semver ranges resolve against these tags. For relative-path plugins the tags live on the **marketplace repo**. For `github`/`url`/`git-subdir` sources they live on the plugin's own repo.
- **Moved tags:** Claude **tolerates** a force-moved tag and fetches the new content. dkify's "published tag is immutable" rule is stricter than Claude's, which is fine.
- **Release channels:** there is no channel concept. You run two marketplaces with different `name`s pointing at different refs.

### 1.4 Private marketplaces and auth

- Claude Code "has no git token of its own, and `marketplace.json` has no field for one". It runs `git` non-interactively with the user's credentials.
  - For `owner/repo` it probes SSH first, then falls back to HTTPS. `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1` skips the probe.
  - For HTTPS, the user runs `gh auth login` and `gh auth setup-git`.
  - `GITHUB_TOKEN` alone does not authenticate the background auto-update. It works only via a credential helper.
- **CI:** export `GH_TOKEN` and run `gh auth setup-git`. The default workflow token can't read another private repo.
- **Seed images:** use `CLAUDE_CODE_PLUGIN_SEED_DIR`, built with `CLAUDE_CODE_PLUGIN_CACHE_DIR`.
- **Archive sources:** `headers` or `headersHelper` (a command that prints JSON headers).
- **claude.ai org sync:** the marketplace repo must be private or internal, some source types are refused, and a top-level `bin/` is rejected.

### 1.5 Team and enterprise settings

- **Registering and enabling:** `extraKnownMarketplaces` (alias `additionalMarketplaces`) plus `enabledPlugins` (`"name@marketplace": true|false`). These can go in the repo's `.claude/settings.json`, where they apply only after folder trust, or in managed settings.
- **Managed-only controls:** `strictKnownMarketplaces` (allowlist; supports `owner/*` and `hostPattern`), `blockedMarketplaces`, `disableSideloadFlags`, `strictPluginOnlyCustomization`, `pluginSuggestionMarketplaces`, and per-marketplace `autoUpdate`.
- **Repo-scoped install:** `claude plugin marketplace add … --scope project` writes the entry into `.claude/settings.json`.
- **Cross-agent convention:** VS Code agent plugins **also read** these two keys from `.claude/settings.json` (https://code.visualstudio.com/docs/copilot/customization/agent-plugins). They are therefore a cross-agent convention now, not Claude-private.

### 1.6 Official Anthropic marketplaces (observed layout)

- **`anthropics/claude-plugins-official`**, marketplace name `claude-plugins-official`:
  - Layout: `.claude-plugin/marketplace.json`, `plugins/<first-party>/`, `external_plugins/<name>/`.
  - Third-party entries are `git-subdir` or `url` with `ref` and `sha` pins.
  - It carries a `renames` map and `"$schema": "https://anthropic.com/claude-code/marketplace.schema.json"`.
- **`anthropics/skills`**, marketplace name `anthropic-agent-skills`:
  - Layout: `skills/<name>/SKILL.md`, `spec/agent-skills-spec.md`, `template/SKILL.md`.
  - Its marketplace entries are **`"source": "./", "strict": false, "skills": ["./skills/xlsx", …]`**. Several "plugins" are carved out of one shared skills tree with no per-plugin `plugin.json`. This pattern is directly useful to dkify.
- **`anthropics/claude-code`** also carries a `.claude-plugin/` marketplace and `plugins/`.
- **plugin-dev** (in `claude-plugins-official/plugins/plugin-dev`) contains `agents/`, `commands/create-plugin.md`, and `skills/{agent,command,hook,mcp,plugin-structure,skill}-development/` with `references/`, `examples/` and `scripts/`. It is the canonical "how to build a plugin" template.

---

## 2. Codex (OpenAI)

### 2.1 Skills

Docs: https://developers.openai.com/codex/skills, which redirects to learn.chatgpt.com/docs/build-skills. Source: `codex-rs/ext/skills/src/host_roots.rs`.

**Discovery locations:**

- **Repo:** `.agents/skills/` in every directory from the project root down to the cwd.
- **Project config layer:** `<project>/.codex/skills/`. The source pushes `config_folder.join("skills")` for the Project layer.
- **User:** `~/.agents/skills/`. `$CODEX_HOME/skills` (`~/.codex/skills`) is still read but is **commented "Deprecated … kept for backward compatibility"**.
- **Admin:** `/etc/codex/skills`.
- **System:** a built-in cache.

**Other behaviour:**

- Duplicate names are not merged; both appear.
- Optional per-skill `agents/openai.yaml` holds `interface{display_name, icon_small…}` and `policy.allow_implicit_invocation`.
- Invocation is `$skill`, `/skills`, or implicit.
- Disable a skill via `[[skills.config]] path=… enabled=false` in `config.toml`.
- The skill parser checks `name` length only (≤64). It is looser than the spec.

**Implication:** dkify's `.codex/skills/…` render still works, but the documented forward path is `.agents/skills/`.

### 2.2 Plugins and marketplace

Docs: https://developers.openai.com/codex/plugins/build and https://developers.openai.com/plugins/build/plugins. Launched 2026-03-27 (reported: https://winbuzzer.com/2026/03/31/openai-launches-plugin-marketplace-codex-enterprise-controls-xcxwbn/).

Manifest precedence, from `codex-rs/utils/plugins/src/plugin_namespace.rs` and `core-plugins/src/manifest.rs`:

1. Root `plugin.json` (Agent Plugins, `$schema https://agent-plugins.org/schemas/1.0.0/plugin.schema.json`), with Codex specifics under `extensions."com.openai"` (`apps`, `hooks`, `interface`).
2. `.codex-plugin/plugin.json`: the compatibility overlay. Fields: `name, version, description, author, skills, hooks, apps (.app.json), mcpServers, interface{displayName, shortDescription, longDescription, developerName, category, capabilities, websiteURL, privacyPolicyURL, termsOfServiceURL, defaultPrompt, brandColor, composerIcon, logo, screenshots}`.
3. Alternates: `.claude-plugin/plugin.json` and `.cursor-plugin/plugin.json`.

Marketplace files read (source): `.agents/plugins/marketplace.json`, `.agents/plugins/api_marketplace.json`, `.claude-plugin/marketplace.json`, `.cursor-plugin/marketplace.json`. The personal catalog is `~/.agents/plugins/marketplace.json`.

Marketplace schema:

```json
{ "name": "bmad", "interface": { "displayName": "BMAD" },
  "plugins": [ { "name": "bmad-method",
                 "source": { "source": "local", "path": "./plugins/method" },
                 "policy": { "installation": "AVAILABLE", "authentication": "ON_INSTALL" },
                 "category": "Productivity" } ] }
```

Source types in Codex (from the source enum):

| Type | Fields |
|---|---|
| bare path string | the path itself |
| `local` | `path` |
| `url` | `url, path?, ref?, sha?` |
| `git-subdir` | `url, path, ref?, sha?` |
| `npm` | `package, version?, registry?` |

**Pitfall:** Codex has **no `github` source type**, and unknown shapes deserialize to `Unsupported`. A Claude-style `{"source":"github","repo":…}` entry is unusable in Codex. **A dual-use `.claude-plugin/marketplace.json` must use relative paths, `url` or `git-subdir` only.**

**CLI:**

```
codex plugin marketplace add owner/repo
codex plugin marketplace add owner/repo --ref main
codex plugin marketplace add <git-url> --sparse .agents/plugins
codex plugin marketplace add ./local-root
codex plugin marketplace list|upgrade|remove
```

Enable a plugin with `[plugins."name@marketplace"] enabled = true`. Workspace admins "can import and sync a GitHub marketplace for their team" (https://learn.chatgpt.com/docs/plugins). Private repos use the user's git credentials.

### 2.3 AGENTS.md

AGENTS.md is contributed to the AAIF (Linux Foundation) alongside MCP and goose: https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation.

Claude Code now reads `AGENTS.md` directly (v2.1.277+), **but only when no `CLAUDE.md` exists in the cwd or above it** (https://code.claude.com/docs/en/memory). A pointer `CLAUDE.md` must therefore `@AGENTS.md`-import it, or Claude will read the pointer and not the rules. This is relevant to #426 ("AGENTS.md canonical, CLAUDE.md pointer").

---

## 3. Standards and other agents

### 3.1 Agent Skills

- **Spec:** https://agentskills.io/specification. Repo: https://github.com/agentskills/agentskills. It was "originally developed by Anthropic, released as an open standard"; I found no foundation governance.
- **Frontmatter:**
  - `name`: required; ≤64 chars; `[a-z0-9-]`; no leading, trailing or double hyphen; **must match the directory name**.
  - `description`: required; ≤1024 chars.
  - Optional: `license`, `compatibility` (≤500 chars), `metadata` (string→string map), `allowed-tools` (experimental).
- **Directories:** `scripts/`, `references/`, `assets/`.
- **Progressive disclosure:** about 100 tokens of metadata, a body under 5k tokens, and fewer than 500 lines.
- **Validator:** `skills-ref validate`.
- **Claude extensions:** Claude adds many keys (`disable-model-invocation, user-invocable, context: fork, model, effort, paths, arguments, hooks…`). Uploading a skill to claude.ai fails on non-spec keys.
- **Consequence for dkify:** its per-agent frontmatter rewrite is correct, and the portable copy should carry **only the six spec keys**.

### 3.2 Agent Plugins

- **Status:** 1.0.0 published, 1.1.0 working draft. Repo: https://github.com/agentplugins/agent-plugins-spec. Site: https://agent-plugins.org.
- **Manifest:** root `plugin.json` with a closed schema. Allowed keys: `$schema` (required, e.g. `https://agent-plugins.org/schemas/1.1.0/plugin.schema.json`), `name` (required; `[a-z0-9.-]` — **periods allowed in plugin names**), `version, description, author, homepage, repository, license, keywords, extensions{ "<reverse-dns>": {…} }`.
- **Fixed component locations:** only `skills/` and `mcp.json`, and `mcp.json` has its own `$schema`. Client-specific files go under top-level `<reverse-dns>/` directories.
- **Runtime variables:** `PLUGIN_ROOT` and `PLUGIN_DATA`.
- **Out of scope:** commands, hooks, agents, rules and LSP ("too client-specific"). Dependencies, signatures, secrets and enterprise controls are listed in FUTURE_CONSIDERATIONS.md.
- **No marketplace format.**
- **Adopters:** Codex (preferred format), Cursor, VS Code, Qwen Code (`agent-plugins-v1/manifest.ts`), Kiro and Copilot (reported by https://blakecrosley.com/blog/agent-plugins-standard). Claude Code does **not** read root `plugin.json`.

### 3.3 Gemini CLI extensions

Docs: https://geminicli.com/docs/extensions/reference/ and https://github.com/google-gemini/gemini-cli/blob/main/docs/extensions/releasing.md

- **Manifest `gemini-extension.json`:** `name` (matches the directory), `version, description, mcpServers{command,args,cwd}, contextFileName (default GEMINI.md), excludeTools, settings (→ .env), themes, plan, migratedTo`.
- **Components:** `commands/*.toml`, `skills/`, `agents/`, `hooks/hooks.json`, `policies/*.toml`, and the `GEMINI.md` context file. The context file loads always-on rules, which neither Claude nor Codex plugins can do.
- **Variables:** `${extensionPath}`, `${workspacePath}`, `${/}`.
- **Install:** `gemini extensions install <git-url|path> [--ref] [--auto-update] [--pre-release] [--consent]`. Updates come from the ref's branch or the GitHub "Latest" release. Gallery listing is automatic for public repos with the topic `gemini-cli-extension`.
- **Manifest must be at the repo or archive root.** No marketplace file, no subdirectory install.
- **Skills:** `~/.gemini/skills`, `~/.agents/skills`, `.gemini/skills`, `.agents/skills` (`.agents` wins over `.gemini`). Source: https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/skills.md.

### 3.4 goose (AAIF)

- **Recipes:** YAML with `title, description, instructions|prompt` required, and optional `version, parameters, extensions, sub_recipes, settings, response`. Discovered from the cwd, `GOOSE_RECIPE_PATH`, or `GOOSE_RECIPE_GITHUB_REPO` (which needs `gh` auth). Source: https://goose-docs.ai/docs/guides/recipes/recipe-reference/.
- **Skills:** current source (`aaif-goose/goose`, `crates/goose/src/sources.rs`) reads skills from `.agents/skills`, and agents from `.agents/agents`, `.goose/agents` and `.claude/agents`. The recipe docs don't mention skills yet.

### 3.5 Cursor

- **Formats:** root `plugin.json` (Agent Plugins) or `.cursor-plugin/plugin.json`.
- **Cursor plugin fields:** `name` plus metadata, `logo`, and component paths `rules, agents, skills, commands, hooks, mcpServers, variables` (a JSON-Schema of `${VAR}`s).
- **Default directories:** `rules/*.mdc`, `skills/`, `agents/`, `commands/`, `hooks/hooks.json`, `mcp.json`.
- **Marketplace:** multi-plugin repos use `.cursor-plugin/marketplace.json` (`name, owner, plugins`).
- **Team marketplaces:** Teams/Enterprise admins import a team marketplace from a GitHub repo and mark plugins Required or Optional per access group.
- **Skills:** read from `.agents/skills`, `.cursor/skills`, and legacy `.claude/skills` and `.codex/skills`.

Sources: https://cursor.com/docs/reference/plugins, https://cursor.com/docs/context/skills, https://forum.cursor.com/t/cursor-2-6-team-marketplaces-for-plugins/153484.

### 3.6 opencode

- **Skills:** `.opencode/skills`, `.claude/skills`, `.agents/skills`, walking up to the git worktree, plus global `~/.config/opencode/skills`, `~/.claude/skills` and `~/.agents/skills`.
- **Strict name regex:** `^[a-z0-9]+(-[a-z0-9]+)*$`.
- **Plugins:** npm packages listed in `opencode.json`.

Source: https://opencode.ai/docs/skills/.

### 3.7 VS Code agent plugins

- **Auto-detected formats:** Agent Plugins 1.0 root `plugin.json`, Copilot `plugin.json`, Claude `.claude-plugin/plugin.json`, and legacy `.plugin/plugin.json`.
- **Default marketplaces:** `github/copilot-plugins` and `anthropics/claude-code`. More are added with `chat.plugins.marketplaces` (owner/repo, git URLs or file URIs; private repos are cloned).
- **Workspace recommendations:** `extraKnownMarketplaces` and `enabledPlugins` in `.claude/settings.json` or `.github/copilot/settings.json`.

Source: https://code.visualstudio.com/docs/copilot/customization/agent-plugins.

### 3.8 Qwen Code

- Loads Claude-format `.claude-plugin/marketplace.json`, fetched via the GitHub API or `raw.githubusercontent`.
- Converts Claude plugins, Gemini extensions, Qoder plugins and Agent Plugins v1 into its own format (`packages/core/src/extension/{marketplace,extension-converter}.ts`).
- Skills: `.qwen/skills` and `.agents/skills`.

### 3.9 Others with plugin marketplaces

- **Factory Droid:** `.factory-plugin/plugin.json`, the official marketplace `Factory-AI/factory-plugins`, and `droid plugin marketplace add`/`install` with `--scope user|project`. Source: https://docs.factory.ai/cli/configuration/plugins.
- **Devin:** `.devin-plugin/plugin.json`, with a fallback to `.claude-plugin/plugin.json`. Playbooks were migrated to skills-only plugins. The marketplace is `CognitionAI/devin-marketplace` plus org and enterprise additions. Sources: https://docs.devin.ai/product-guides/plugins and https://docs.devin.ai/product-guides/plugin-ecosystem.

### 3.10 MCP registry

- **Namespaces:** `io.github.<user>/<server>` requires GitHub auth. `com.example/<server>` requires proof of domain ownership via DNS or HTTP.
- **Packages:** the official registry allows only trusted public package registries ("Private registries and alternative mirrors are not allowed").
- **Private catalogs:** handled by **subregistries** that implement the same generic API (Smithery and PulseMCP are examples, and self-hosted ones are possible).
- **Metadata namespacing:** `_meta` keys use reverse-DNS namespacing.

Sources: https://github.com/modelcontextprotocol/registry/blob/main/docs/reference/server-json/official-registry-requirements.md and https://github.com/modelcontextprotocol/registry/blob/main/docs/design/ecosystem-vision.md.

**Relevance to dkify:** if a dkify plugin ships an MCP server, publish it under `io.github.data-kinetic/<name>` only when public. Private servers stay as `mcp.json` entries inside the private marketplace.

---

## 4. Harness templates and starter kits

| Kit | Structure / manifest | Distribution | Versioning | Private / public | Multi-agent |
|---|---|---|---|---|---|
| **github/spec-kit** (https://github.com/github/spec-kit) | `extension.yml` (`schema_version`, `extension{id,name,version,description,category,effect: read-only\|read-write,author,repository,license}`, **`requires{speckit_version: ">=0.1.0", tools[{name,version,required}]}`**, **`provides{commands[{name: "speckit.<ext>.<cmd>", file, description, aliases}], config[{name,template}]}`**), `commands/*.md`, `config-template.yml`. Also has presets, bundles, integrations and workflows, each with its own `catalog.json` | **Catalog stack** of `catalog.json` URLs in `.specify/extension-catalogs.yml` or `~/.specify/…` with `priority` and **`install_allowed: true\|false`** (discovery-only catalogs). Installs to `.specify/extensions/<id>/` | semver per extension; `requires.speckit_version` checked at install | Private catalogs on GitHub use `GH_TOKEN`/`GITHUB_TOKEN`, attached only to GitHub hosts. Source: https://github.com/github/spec-kit/blob/main/extensions/EXTENSION-USER-GUIDE.md | Renders commands to many agents (the integrations catalog) |
| **obra/superpowers** | One `skills/` tree plus per-agent manifests: `.claude-plugin/{plugin,marketplace}.json`, `.codex-plugin/plugin.json` (with `interface`), `.cursor-plugin/plugin.json`, `.devin-plugin`, `.kimi-plugin`, `.hermes-plugin/plugin.yaml`, `gemini-extension.json` + `GEMINI.md`, `.opencode/plugins`, `hooks/` (including a separate `hooks-cursor.json`), `AGENTS.md` | The repo **is** the plugin: a self-marketplace `source: "./"` for Claude; Gemini installs from the repo root | `.version-bump.json` lists 11 files and fields bumped together | Public | Natively installable in about 8 agents from one repo |
| **BMAD-METHOD** / **bmad-plugins** | `skills/<bmad-*>/SKILL.md` + `customize.toml` + `module-manifest.toml`; modules (`bmod-*`) in separate repos | `npx skills add …`; the **`bmad-code-org/bmad-plugins`** repo has both `.claude-plugin/marketplace.json` (`strict:false`, relative `./plugins/method`) and `.agents/plugins/marketplace.json` (`local` source, `policy`) over one `plugins/<name>/` tree with a `.codex-plugin/plugin.json` | Shared version across plugins (`6.13.0-next`) | Public | Claude and Codex from one marketplace repo |
| **Fission-AI/OpenSpec** | `openspec/` project dir, `skills/`, `.agents/`, schemas | npm CLI | npm semver | Public | Multi-agent via generated files |
| **Anthropic plugin-dev** / `anthropics/skills` template | `template/SKILL.md`; the plugin-dev plugin is a plugin-authoring harness | Official marketplaces | Commit SHA or `version` | Public | Claude |
| **OpenAI Agents SDK** (openai-agents-python) | A library, not a harness template; its repo uses `.agents/` + `AGENTS.md` + `PLANS.md` for its own agent tooling | pip | semver | Public | n/a |
| **Vercel `skills` CLI** (https://github.com/vercel-labs/skills) | Installs `SKILL.md` folders into 80 agents, symlinked to one canonical copy by default | git or npm sources; private via git credentials, `gh` or `GH_TOKEN` | **Checked-in `skills-lock.json`**: `source, sourceUrl, ref, sourceType, skillPath, computedHash` (SHA-256 of the folder contents), deliberately **timestamp-free** "to minimize merge conflicts" | both | yes |
| **Factory droids / Devin playbooks** | `.factory/droids/*.md`; Devin playbooks are now skills inside `.devin-plugin` plugins | Vendor marketplaces with org layers | plugin `version` | Org marketplaces | single vendor |
| **Cline / Roo** | `.clinerules/` (+ `workflows/`), `.roomodes`, memory-bank as copied files | copy-paste or community prompt repos (`cline/prompts`) | none | none | none |

(Roo Code is reported to be shutting down: https://cursor-alternatives.com/blog/roo-code-rules/. Not verified.)

**Closest to the dkify harness: spec-kit extensions.**

- **Shared features:** a namespaced command ID (`speckit.<ext>.<cmd>`, the same shape as `<harness>.<verb>`), `requires.speckit_version`, seeded config templates, a read-only/read-write `effect` flag, and a catalog stack with discovery-only catalogs.
- **What spec-kit lacks:** a repo-local "render FROM the app" mode, a lockfile with content hash, an ownership manifest, verify-in-CI, and visibility or leak rules. dkify's design is stronger on all of these.

**Closest to the dkify marketplace: `bmad-plugins` + `anthropics/skills`**

- bmad-plugins shows one tree with two native catalogs.
- anthropics/skills shows `strict:false` entries that carve plugins out of shared skill directories.

**What to copy:**

- **From spec-kit:** the `requires` shape (a range plus required tools), `provides.config[{name, template}]`, the `effect` flag, and discovery-only catalogs.
- **From superpowers:** a single version source bumped into every manifest by a tool.
- **From Vercel `skills`:** the timestamp-free, per-entry, content-hashed lock.
- **From Claude:** the `renames` map (append-only), `forceRemoveDeletedPlugins`, `<name>--v<semver>` tags, and `claude plugin tag`-style pre-tag checks.
- **From Codex:** `policy.installation` (AVAILABLE, INSTALLED_BY_DEFAULT, NOT_AVAILABLE) as a catalog-level default.

**What to avoid:**

- **Cline/Roo-style copy-paste:** no version, which is exactly the Stryker divergence problem.
- **superpowers-style hand-maintained per-agent manifest sprawl:** generate the manifests instead.
- **spec-kit's catalog-of-URLs without a lock:** reproducibility depends on catalog freshness.

---

## 5. Public/private split elsewhere

| Ecosystem | Public / private split | Pin / lock | Auth |
|---|---|---|---|
| Homebrew taps (https://docs.brew.sh/How-to-Create-and-Maintain-a-Tap) | `homebrew/core` vs any `user/homebrew-x` tap; private tap = private git repo via `brew tap user/x <url>` | none for taps; formula `url` + `sha256` pins artifacts; `brew bundle` writes `Brewfile.lock.json` | git creds; `HOMEBREW_GITHUB_API_TOKEN` for private release assets |
| npm scopes (https://docs.npmjs.com/cli/v10/using-npm/scope) | `@scope` mapped to a registry in `.npmrc` (`@acme:registry=…`), so the public and private registries coexist per scope | `package-lock.json` holds resolved URL + `integrity` (SRI hash) | `.npmrc` `_authToken` per registry host |
| Terraform (https://developer.hashicorp.com/terraform/language/files/dependency-lock) | public registry vs private registry (HCP) vs `git::…?ref=` module sources | `.terraform.lock.hcl` locks **providers only**, with `h1:` content hashes and `zh:` zip hashes. "Terraform does not remember version selections for remote modules," so modules need exact versions or refs | registry tokens in CLI config; git creds for git sources |
| dbt packages (https://docs.getdbt.com/docs/build/packages) | hub (`package:` + semver range) vs `git:` + `revision` vs **`private: org/repo` + `provider: github\|gitlab\|ado`** | `package-lock.yml` pins every package to a commit/version plus `sha1_hash`; `dbt deps --upgrade` to move | platform Git integration or SSH; env tokens must be `DBT_ENV_SECRET_*` |
| pre-commit (https://pre-commit.com/#pre-commit-autoupdate) | any git repo URL; private = git creds | `rev:` per repo in config (tag or SHA); `autoupdate --freeze` rewrites tags to SHAs; no separate lock | git creds |
| Helm (https://helm.sh/docs/topics/registries/, https://helm.sh/docs/helm/helm_dependency/) | public repos/Artifact Hub vs private HTTP repo or OCI registry | `Chart.lock` with `digest` | `helm registry login` / repo creds |
| GitHub Actions (https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions) | Marketplace (public repos) vs private or internal actions shared within the org/enterprise via repo access settings | recommended: pin to a full commit SHA; no lockfile | `GITHUB_TOKEN` scoped to the org's access policy |

**Common lessons:**

1. **Visibility is enforced by the host (repo or registry ACL), never by a flag in the index.** This matches the proposal.
2. **The winners lock a content hash, not just a ref:** npm `integrity`, Terraform `h1:`, Helm `digest`, dbt `sha1_hash`.
3. **Keep tokens out of manifests.** Delegate to the git credential helper or `gh`, as Claude, Codex, the `skills` CLI and dbt `private:` do. spec-kit's host-scoped `GITHUB_TOKEN` attachment is the exception, and it is safe only because it is GitHub-host-only.
4. **Terraform's module gap is the cautionary tale.** A lock that covers only some dependency types gets bypassed.

---

## 6. Comparison matrix: dkify v3 vs external practice

| Design point | dkify v3 proposal | External practice | Verdict |
|---|---|---|---|
| Term "plugin" = external integration | yes | Claude, Codex, Cursor, VS Code, Factory and Devin use "plugin" for any bundle (skills, MCP, hooks), not only integrations; Gemini uses "extension" | OK, but dkify's "plugin" is narrower. Say so in the vocabulary contract |
| Agent Plugins "standardises" plugin (§2) | cited as support | Real, but Anthropic and Google are not parties; only skills + MCP; not AAIF | **Correct the wording** |
| Command ID `<name>.<verb>` rendered as skill | yes | Agent Skills and opencode forbid `.` in skill names; Claude and Codex namespace natively as `plugin:skill` | **Contradicted.** Render dirs and names as `<name>-<verb>` |
| Marketplace index | `marketplace.yaml` (dkify) + generated `.claude-plugin/marketplace.json` from 3.3 | `.claude-plugin/marketplace.json` is read by Claude, Codex, Qwen and VS Code (via Claude format); Codex also reads `.agents/plugins/marketplace.json` | **Generate in 3.2.** "Codex undocumented" is wrong |
| Visibility per repo, no mixed repos | yes | Claude: "Host separate marketplaces for separate audiences"; all registries enforce by ACL | **Confirmed** |
| Per-entry tag `<name>--v<semver>` | yes | Claude's documented convention (`claude plugin tag`) | **Confirmed**; also adopt its pre-tag checks |
| Immutable tags | enforced by `marketplace validate` | Claude tolerates moved tags; Agent Plugins has no rule; Go/npm treat published versions as immutable | Keep (stricter is fine) |
| Lock with ref + SHA + content hash | `.dk/dkify.lock` | npm integrity, Helm digest, dbt package-lock, Vercel `skills-lock.json` (computedHash, timestamp-free); Claude, Codex and Gemini have **no** project lock | **Confirmed and differentiating.** Make it timestamp-free, one key per entry |
| Auth = user's gh/git creds, never stored | yes | Identical to Claude, Codex and the skills CLI; Claude also documents CI via `GH_TOKEN` + `gh auth setup-git` | **Confirmed.** Copy Claude's CI note |
| Hard error on missing access | yes | Claude fails install and quietly keeps the old checkout on background refresh | Good |
| Repo-local harness renders FROM app | yes | No external equivalent. Closest: Claude "skills-dir plugins" (`.claude/skills/<x>/.claude-plugin/plugin.json`), nested `.claude/skills` in subdirs | Novel. Fine |
| Harness RULES.md into AGENTS.md block | yes | Claude and Codex plugins **cannot** inject always-on rules (plugin-root CLAUDE.md is ignored); Gemini can (`contextFileName`); Claude reads AGENTS.md only when no CLAUDE.md exists | **Confirmed as the right route.** Ensure CLAUDE.md imports AGENTS.md |
| Never write `extraKnownMarketplaces`/`enabledPlugins` | yes | These keys are now read by Claude **and VS Code**; `--scope project` writes them | OK as default. Consider an opt-in `dkify plugin add --native-claude` later |
| Plugin runtime in own pinned env | uv tool/pipx or MCP | Agent Plugins `PLUGIN_DATA`, Claude `${CLAUDE_PLUGIN_DATA}` (survives updates) | Align the env location with `PLUGIN_DATA` semantics |
| Codex skill path | `.codex/skills` | Documented forward path is `.agents/skills`; `.codex/skills` still read via the project config layer | **Plan migration to `.agents/skills`**, with duplicate-load care |
| Gemini/Qwen render as TOML commands | yes | Both now support SKILL.md skills (`.gemini/skills`, `.qwen/skills`, `.agents/skills`) | Consider switching to skills |

---

## 7. Recommendations

### 7.1 Repo trees

Public: `data-kinetic/dkify-plugins`, marketplace name `dkify`. Every entry uses a relative path or `git-subdir` (no `github` type).

```
dkify-plugins/
├── marketplace.yaml                    # dkify canonical index: visibility: public, entries[]
├── .claude-plugin/marketplace.json     # GENERATED (Claude, Codex, Qwen, VS Code all read this)
├── .agents/plugins/marketplace.json    # GENERATED (Codex-native: policy.installation/authentication)
├── plugins/
│   └── plane/
│       ├── plugin.yaml                 # dkify manifest (dk.plugin.v1): requires.dkify, env, config
│       ├── plugin.json                 # GENERATED Agent Plugins root manifest ($schema, name, version, extensions.com.data-kinetic.dkify)
│       ├── .claude-plugin/plugin.json  # GENERATED (name, version, description, userConfig from requires.env)
│       ├── skills/<plane-sync>/SKILL.md   # hyphenated, Agent-Skills-conformant, 6 spec keys only
│       ├── mcp.json                    # Agent Plugins MCP (stdio via ./scripts/…, PLUGIN_DATA env)
│       ├── .mcp.json                   # GENERATED Claude form (${CLAUDE_PLUGIN_ROOT})
│       ├── scripts/                    # executables here, NOT bin/ (claude.ai org sync rejects bin/)
│       └── config/plane.example.yaml
├── harnesses/
│   └── <generic-template>/ harness.yaml, RULES.md, skills/, config/*.example.yaml
├── schemas/                            # dk.plugin.v1.json, dk.marketplace.v1.json
└── .github/workflows/validate.yml      # dkify marketplace validate + claude plugin validate --strict + skills-ref validate
```

Tags: `plane--v1.2.0`. Claude's tag convention and dkify's lock use the same tags.

Private and per-customer repos use the same tree. Only these change:

- `marketplace.yaml` sets `visibility: private` (and `scope: customer:stryker` for customer repos).
- The marketplace `name` must be unique per user, e.g. `dkify-internal` and `dk-stryker`.
- Customer repos generate **no** `.agents/plugins`/Claude catalogs unless a customer-side Claude-only user needs them. That keeps the leak surface small.
- Harnesses in the customer repo live at `harnesses/<name>/`.

Consumer repo:

```
<app>/
├── harness/<name>/{harness.yaml, RULES.md, skills/<verb>/SKILL.md}   # repo-local (unchanged)
├── .dk/dkify.lock        # per entry: source, ref, sha, content_sha256 — no timestamps
├── .dk/manifest.json     # owners app:/plugin:/harness:
├── AGENTS.md             # generated block references RULES.md
└── CLAUDE.md             # must contain `@AGENTS.md` (Claude skips AGENTS.md when CLAUDE.md exists)
```

### 7.2 Should the marketplace be natively installable in Claude, Codex and Gemini at once?

**Claude + Codex (+ Qwen, VS Code, Devin): yes, and cheaply, from 3.2.** One generated `.claude-plugin/marketplace.json` plus `.agents/plugins/marketplace.json` over a `plugins/<name>/` tree covers them. Per-plugin you need `.claude-plugin/plugin.json` and a root Agent Plugins `plugin.json`. bmad-plugins and superpowers prove this works. Constraints:

- **Source types:** relative path, `url` or `git-subdir` only. No `github`.
- **Version:** set it in `plugin.json` only.
- **Executables:** no `bin/`.
- **Skills:** names must be hyphenated.
- **MCP config:** needs both `.mcp.json` (Claude) and `mcp.json` (Agent Plugins).

**Gemini: not from a monorepo.** Gemini requires `gemini-extension.json` at a repo or archive root and has no marketplace file. There are two options:

- (a) Publish per-plugin GitHub Release archives with the manifest at the archive root. Gemini checks the "Latest" release per *repo*, so this works cleanly only with one extension per repo.
- (b) Leave Gemini to dkify's own rendering.

**Recommend (b).**

**Native install is a convenience lane, not the primary path.** dkify stays the resolver. Native installs bypass `dkify.lock`, the leak rule, requires-enforcement and the ownership manifest. If a user has both, the same skill appears twice (`/plane:plane-sync` from the plugin plus the dkify render in `.claude/skills`). Document "one or the other per repo". `dkify doctor` should detect `enabledPlugins` entries for a dkify marketplace alongside dkify-owned renders of the same plugin.

**Customer-scoped repos: do not emit native catalogs by default.** Claude's background auto-update, org sync and VS Code's cloning all widen where customer content lands (plugin caches in `~/.claude/plugins`, claude.ai org sync).

### 7.3 What the harness manifest should borrow

```yaml
$schema: https://…/dk.app-harness.v1.json
name: dataset                 # Agent-Plugins-compatible name; skill dirs become dataset-<verb>
version: 0.1.0
description: …                # needed for catalogs (Claude/Codex show it)
requires:
  dkify: ">=3.1,<4"           # spec-kit requires.speckit_version shape
  plugins: [{name: plane, version: "^1"}]   # Claude dependencies object shape {name, version, marketplace?}
  tools: [{name: uv, version: ">=0.8", required: true}]   # spec-kit requires.tools
effect: read-write            # spec-kit: read-only | read-write (useful for gates/leak review)
cli: {command: [uv, run, dk-data], contract: dk.app-harness-cli.v1}
skills: [{verb: onboard, source: skills/onboard/SKILL.md}]
rules: RULES.md
config: [{name: dataset.yaml, template: config/dataset.example.yaml}]   # spec-kit provides.config
secrets: [{name: PLANE_API_KEY, description: …, sensitive: true}]     # Claude userConfig{sensitive}; Cursor variables
```

Also add these from Claude:

- `renames` in `marketplace.yaml`.
- A `deprecated`/removal path (Claude has none, so dkify can do better).
- `displayName` separate from `name`.

**Do not borrow:**

- **Claude `version`-as-cache-key semantics.** dkify's lock SHA is better.
- **Codex `interface` UI fields.** Generate them only when emitting native catalogs.

### 7.4 Pitfalls

1. **Dotted skill names** (`dataset.onboard`) are invalid under Agent Skills and rejected by opencode. dkify already fixed this once (`dk.*` → `dk-*`).
2. **Duplicate skill loading.** Cursor reads `.agents`, `.cursor`, `.claude` and `.codex` skills. opencode reads `.opencode`, `.claude` and `.agents`. goose reads `.agents`. Rendering one skill into several of these directories lists it several times. Pick one directory per agent family and record which agents read which paths.
3. **The Claude `github` source type is invisible to Codex.** Use `git-subdir` or `url`.
4. **The Claude marketplace `name` is global per user.** Two customer repos cannot both be named `dkify-private`.
5. **Background auto-update and org sync copy content into caches** (`~/.claude/plugins/cache`, `~/.codex/plugins/cache`, claude.ai). The leak rule must treat "emit a native catalog" as an outbound path.
6. **No `bin/` at the plugin root** if claude.ai org sync is ever used.
7. **`version` in both `plugin.json` and the marketplace entry.** `plugin.json` silently wins.
8. **`CLAUDE.md` pointer without `@AGENTS.md`.** Claude will not load AGENTS.md, so RULES.md goes missing.
9. **Claude plugin-root `CLAUDE.md` is ignored.** Harness rules can't ride inside a native Claude plugin.
10. **Agent Plugins is a moving target.** 1.1.0 is a draft, and `$schema` is required and version-exact. Generate it, and pin the version dkify targets.
11. **`GITHUB_TOKEN` in env ≠ git auth.** Claude uses it only via a credential helper. Document `gh auth setup-git` for dkify's git fetches, or have dkify call `gh`.
12. **Terraform's lesson.** Lock every entry kind (plugins **and** harnesses, including repo-local `requires.plugins`), or the lock gets bypassed.

### 7.5 Where the v3 proposal is contradicted or imprecise

- §4b "Codex reading `.claude-plugin/marketplace.json` is not documented": **false**. It is documented as legacy-compatible and implemented in `codex-rs/core-plugins/src/marketplace.rs`.
- §4b deferring the Claude catalog to 3.3 "because it adds a second compatibility surface": the surface is now shared by Claude, Codex, Qwen and VS Code, so the payoff is 4× larger. **Move it to 3.2** (generation only, behind validate).
- §2 "Agent Plugins 1.0 standardises that": **imprecise**. Anthropic and Google are not parties, and it covers only skills + MCP.
- §3 namespace `<name>.<verb>` rendered as skill names: **conflicts** with Agent Skills naming. Use `<name>-<verb>` for rendered skills.
- §3 "gemini and qwen get TOML": both now support SKILL.md skills. TOML is optional legacy.
- The codex render target: the forward path is `.agents/skills` (docs), and `~/.codex/skills` is deprecated in source. Repo `.codex/skills` still works.
- Otherwise **confirmed**: `<name>--v<semver>` tags, `ref`+`sha` pinning, user-credential auth, separate repos per audience, and not touching `extraKnownMarketplaces` by default.

---

## Key URLs

- Claude marketplace reference: https://code.claude.com/docs/en/plugins/marketplace-reference
- Claude hosting, private auth, versioning: https://code.claude.com/docs/en/plugins/host-marketplace
- Claude manifest: https://code.claude.com/docs/en/plugins-reference
- Claude dependencies and tags: https://code.claude.com/docs/en/plugins/dependencies
- Claude org policy: https://code.claude.com/docs/en/plugins/org
- Codex plugin packaging: https://developers.openai.com/plugins/build/plugins and https://developers.openai.com/codex/plugins/build
- Codex source (marketplace paths): https://github.com/openai/codex/blob/main/codex-rs/core-plugins/src/marketplace.rs
- Agent Plugins spec: https://github.com/agentplugins/agent-plugins-spec
- Agent Skills spec: https://agentskills.io/specification
- Gemini extensions: https://geminicli.com/docs/extensions/reference/
- VS Code agent plugins: https://code.visualstudio.com/docs/copilot/customization/agent-plugins
- Cursor plugins: https://cursor.com/docs/reference/plugins
- spec-kit extensions: https://github.com/github/spec-kit/blob/main/extensions/EXTENSION-USER-GUIDE.md
- Dual-catalog precedent: https://github.com/bmad-code-org/bmad-plugins
- Multi-agent single repo: https://github.com/obra/superpowers
