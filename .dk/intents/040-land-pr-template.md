# Pointer: dkify work for hub feature 040-land-pr-template

NOT a dkify-repo intent. This file exists so the plan gate, which judges edits under
`packages/py/dkify/**` against *this* project (the subtree carries its own `.dk/config.toml`), can see that the
change has a plan. It is deliberately untracked: it must never reach the public dkify split.

- Hub intent: `.dk/intents/039-land-pr-template.md`
- Hub feature: `.dk/specs/040-land-pr-template/` (`spec.md`, `plan.md`, `tasks.md`)
- Scope: `src/dkify/prtemplate.py` (new), `src/dkify/land.py` (caller + `--dry-run`),
  `src/dkify/swarm.py` (second caller), plus their unit tests.

Remove this file when feature 040 lands.
