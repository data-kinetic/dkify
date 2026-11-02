## dkify

This repo uses dkify: spec-driven development where **the agent does the work and `dkify` reports and verifies**. Agents configured: @@AGENTS@@. Stack: @@STACK@@.

**Before non-trivial work** read `.dk/memory/principles.md` and `.dk/memory/lessons.md`. Plan before code when a change takes three or more steps.

### Workflow

`/dk-specify` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` → `/dk-stage` → `/dk-implement` (one task at a time) or `/dk-swarm` (parallel waves) → `/dk-checklist` → `/dk-finalize` (offered before each PR) → PR → deploy. `/dk-auto` runs the planning half from a brief; `/dk-build` runs the rest — every stage implemented, reviewed and closed. Each feature lives in `.dk/specs/NNN-name/`.

`dkify tasks`, `dkify graph waves`, `dkify stage status` and `dkify task verify` tell you what is true; add `--json` to read them as data.

If dkify itself misbehaves, record it: `dkify feedback add "<what it did, what you expected>"`; it stays on this machine.

### Before every PR

Ask the developer one question before opening any PR: run `/dk-finalize` to add evidence, or skip it? It is their choice each time, and small or invisible changes are good reasons to skip. Record the answer in the feature's `memory/finalize-offer` (`<HEAD sha> run` or `<HEAD sha> skip`), then open the PR, with the evidence in it if they chose to run. In Claude Code and Codex, `gh pr create` waits for that answer.

### Commands

@@COMMANDS@@

### What is enforced, and where

@@ENFORCEMENT@@

### Principle tags

@@TAGS@@

### Attribution

@@ATTRIBUTION@@

### Files

Content between the dk:generated markers is rewritten by `dkify sync`; everything else in this file is yours. To change a dkify command or template for this repo only, put your version at the same path under `.dk/overrides/` — it wins over the central copy. `dkify config explain <key>` documents every setting.
