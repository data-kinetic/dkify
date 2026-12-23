## dkify

This repo uses dkify: spec-driven development where **the agent does the work and `dkify` reports and verifies**. Agents configured: @@AGENTS@@. Stack: @@STACK@@.

**Before non-trivial work** read `.dk/memory/principles.md` and `.dk/memory/lessons.md`. Plan before code when a change takes three or more steps.

@@DOCS@@

### Workflow

`/dk-specify` → `/dk-clarify` → `/dk-plan` → `/dk-tasks` → `/dk-analyze` → `/dk-stage` → `/dk-implement` (one task at a time) or `/dk-swarm` (parallel waves) → `/dk-checklist`. Each feature lives in `.dk/specs/NNN-name/`.

Add `--json` to any command to read its output as data. Use `dkify --json preflight` (or `--write`) to batch intent status, sweep, and `dkify check` in one call.

If dkify itself misbehaves, record it: `dkify feedback add "<what it did, what you expected>"`.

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
