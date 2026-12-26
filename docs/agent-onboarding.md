# Maintainer onboarding

dkify is a portable scaffolding and verification tool. Agents carry out work in their own sessions; the CLI reports state, renders agent tools and verifies results. Optional integrations do not change the core installation requirements.

Start with [the development guide](development.md), [AGENTS.md](../AGENTS.md), and the maintainer [principles](../.dk/memory/principles.md) and [lessons](../.dk/memory/lessons.md). Current implementation, tests and supported contracts define behavior; [owner decisions](../.dk/memory/decisions.md) record authority and changing limits. Use CLI help for current command options.

## Find the current work

Use `dkify tasks`, `dkify graph waves` and `dkify stage status` with an explicit feature where needed. These commands report the current plan; an old handoff or proposed draft does not authorize new work. Keep active and held feature plans, numbered intents and project memory intact. See [intents](intents.md) for the brief convention and [planning draft disposition](planning-drafts.md) for retired inputs.

## Make and verify a scoped change

Plan multi-step work before editing. Resolve the feature through the supported CLI, declare affected consumers and tests, then use `dkify task begin` and `dkify task verify`. Verification owns task commits and completion markers. Preserve failed-attempt evidence and report missing proof explicitly.
`dkify telemetry check` reads a collector configuration against the shipped `dk.telemetry.v1` contract and
names each missing or unknown resource attribute with its file and line, exit 2 — no network, no cluster.

`dkify app check` validates one app's declaration (this repository's own is `.dk/app.toml`) against the vendored
`dkav3.app.v1` schema, its semantic rules and the pinned `.dk/platform/` release. `dkify registry render --check`
holds every tenant row in `registry/tenants.yaml` to the same contract: it renders each row's objects from the
declaration that row names, and `dkify registry fetch` is what caches those declarations first (the one part that
touches the network). The `render:tenants` gate is `fetch` then `render --check`; a hand-edited tree fails it.

Follow the [development checks](development.md#local-setup-and-checks) in isolated temporary projects and homes. Keep shared templates and consumer contracts covered by their existing tests. Review command help, exit codes, NDJSON and user-file preservation when changing those interfaces.

## Agent surfaces

`dkify sync` renders one canonical command body per configured agent (`agents` in `.dk/config.toml`: `claude`,
`codex`, `agy`, `omp`); never hand-edit a render, since the next sync replaces it and `sync --check` names the drift.
A project version goes at the same path under `.dk/overrides/`.

| Agent | Skills | Rules / context | Hooks |
|---|---|---|---|
| Claude Code | `.claude/skills/<name>/SKILL.md`, `.claude/agents/dk-*.md` | `CLAUDE.md` → `@AGENTS.md` | `.claude/settings.local.json` (or `settings.json` with `commit_renders`) |
| Codex | `.agents/skills/<name>/SKILL.md`, `.codex/agents/dk-*.toml` | `AGENTS.md` | `.codex/hooks.json`, `.codex/rules/dkify.rules` |
| Antigravity | `.agents/skills/<name>/SKILL.md` (shared with Codex) | `.agents/rules/dkify.md` → points at `AGENTS.md` | `.agents/hooks.json` |
| OMP (default) | `.omp/skills/<name>/SKILL.md` (`.agents/skills` when it is the only agent), `.omp/agents/dk-*.md` | `AGENTS.md` | `.omp/extensions/dkify.ts` |

Antigravity (`agy`) takes Codex's `$dk-<name>` invocation because the skills directory is shared, and no global
rules or skills are rendered: the global surfaces (`~/.gemini/antigravity/skills/`, `~/.gemini/config/hooks.json`)
belong to the machine owner. Its hooks file is a recorded assumption — `PreToolUse`, `PostToolUse` and `Stop` with
`{"hooks": [{"type": "command", …}]}` and no matcher — taken from a third party's reading of Antigravity, not from
Antigravity's own documentation. Until its event names are confirmed, `dkify check` in CI is the enforcement that is
proven there; when they differ, a hook never fires and nothing reports it.

## Keep authority and evidence separate

Peer messages and telemetry are inputs to review, not owner approval. Confirm authority through the project's recorded decisions and the current owner instruction. Do not copy private operational handoffs, machine details or raw review findings into maintained public guidance.

Use [UPGRADING.md](../UPGRADING.md) for supported migration and recovery limits, [CONTRIBUTING.md](../CONTRIBUTING.md) for contribution expectations and [LICENSING.md](../LICENSING.md) for licensing scope. Removing obsolete files from the current tree does not scrub Git history or establish publication clearance.
