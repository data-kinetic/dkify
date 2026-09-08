# Plan — all agents get the dkify treatment in this scaffold (2026-09-08)

## Goal

This repo is itself a dkify-managed project, but its scaffold provisions **goose only**
(`.dk/config.yaml` → `ai: [goose]`). The documented design (`docs/tech/agents.md`) is that
every configured agent gets the generated context block in its own file (`CLAUDE.md`,
`GEMINI.md`, `QWEN.md`, `.goosehints`) plus the per-agent command surface, with `AGENTS.md`
as the canonical union. Currently `CLAUDE.md` / `GEMINI.md` / `QWEN.md` do not exist at all,
and even the goose surface is stale (`dkify check`: `.goose/recipes/dk.conductor.yaml`
missing — PR #49 shipped the template but the generated recipes were never refreshed).

**Outcome:** all seven agents configured; every agent's context file + command surface
generated; `dkify check` green; context block names all seven.

## Steps

1. **Config** — `.dk/config.yaml`: `ai: [goose]` → all seven
   (`claude, codex, cursor, gemini, goose, opencode, qwen`).
2. **Preview** — `dkify upgrade --check` (offline; no writes). Expect: ADDs for the six new
   agents' files, UPDATE for the stale goose surface (dk.conductor); no CONFLICTs.
3. **Apply** — `dkify upgrade` (adds new agent files, refreshes updated ones).
4. **Context** — `dkify context refresh` (belt-and-braces: regenerates the block in every
   agent's file + `AGENTS.md` from one function).
5. **Verify** —
   - `CLAUDE.md`, `GEMINI.md`, `QWEN.md`, `.goosehints`, `AGENTS.md` all exist;
   - each carries the `dk:generated` block; the header line names all seven agents;
   - `dkify check` passes (including the previously-missing conductor recipe);
   - `git status` shows the new agent surfaces tracked-ready.

## Non-goals

- No change to the `--ai` default/help in `init` (out of scope; this is about this repo's scaffold).
- No headless dispatch budget work; we are not running an agent, just provisioning files.

## Verification gates

- `dkify check` → 0 issues (or issues unrelated to agent provisioning, explained).
- `grep "Agents configured for this project" AGENTS.md CLAUDE.md GEMINI.md QWEN.md .goosehints`
  → all five name all seven agents.