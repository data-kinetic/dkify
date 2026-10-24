---
id: "022"
title: "Lean, typed intent template scaffolded by init"
kind: "feature"
status: "complete"
owner: "Nick King"
created: "2026-10-24"
updated: "2026-10-24"
version: "1.0.0"
appetite: "one PR"
features: []
---

# Intent: every new project gets an intents folder and a short brief template that fits the work

## Outcome

`dkify init` creates `.dk/intents/` with a README, and `templates/intent.md` is a lean core whose `kind:` adds only the sections that kind needs. `/dk-auto` and `/dk-specify` both read an intent, link the feature back through `features:`, and never append progress to it.

## Users and situation

When a maintainer starts a piece of work, they want a short brief the agent turns into a spec without re-asking known answers, so the brief stays readable and the spec stays traceable to it.

## Current state (verified)

- `dkify init` created `.dk/specs` but not `.dk/intents` (`src/dkify/scaffold.py:395` at f4af66f9).
- `/dk-specify` did not mention intents; `/dk-auto` and `/dk-plan` did.
- Only 1 of this repo's 21 intents (017) followed the 170-line template; 018–021 are 17–41 lines; none links its spec.

## Workstreams

### W1. Lean typed template and scaffold (P1)

- **Do:** replace the template with a core (Outcome, Users and situation, Current state, Workstreams, Constraints, Out of scope, Known answers, Decisions only a person makes, Verification, Open questions) and a `kind:` appendix (bugfix, refactor, ops, spike). Move the how-to into `docs/intents.md`. Seed `.dk/intents/README.md` on init.
- **Don't:** add a numbering command (core line budget, #740) or rewrite existing intents.
- **Done when:** `tests/acceptance/test_init_sync.py::test_init_seeds_intents_readme_and_keeps_an_existing_one` passes, with the skill-lint and licensing suites green.

## Constraints

- Section names `/dk-auto` maps stay stable; skills stay under the 9 KB lint budget; the new scaffold file is listed under the MIT-0 grant in `REUSE.toml`.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Add `templates/intents-readme.md` to the MIT-0 scaffold grant | Nick King | PR review |
