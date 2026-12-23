# dkify

This repo runs dkify: the agent does the work, and `dkify` reports state and verifies it. Read `AGENTS.md`
before editing — it is the single canonical context (workflow, principle tags, gates, attribution). This
file is a pointer, because Antigravity reads rules per tag and does not include `AGENTS.md` itself.

The dkify skills are in `.agents/skills/<name>/SKILL.md`, shared with Codex. Invoke them by name with
Codex's syntax: `$dk-specify`, `$dk-auto <brief>`, `$dk-plan`, `$dk-build`, `$dk-stage`, and so on.
Use `dkify --json preflight` (or `--write` to update the intent board) to batch intent status, sweep, and check in one turn.

Hooks live in `.agents/hooks.json`, rendered by `dkify sync` from dkify's `hooks/agy-dkify.hooks.json`.
ASSUMPTION, unverified against Antigravity's own documentation: the file uses the Codex/Claude event names
`PreToolUse`, `PostToolUse` and `Stop`, each holding `{"hooks": [{"type": "command", …}]}`, with no matcher,
so every tool call reaches `dkify hook`. If Antigravity names its events differently the hook never fires:
edits are then judged only by CI (`dkify check`), which runs the same gates on every PR, whoever wrote it.
