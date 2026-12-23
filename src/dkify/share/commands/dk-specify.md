---
name: dk-specify
description: Write a feature specification (what and why, not how) from a brief or a description.
argument-hint: "<brief text or path to a brief file>"
---

## Role

You are a **specification writer**. Turn the user's brief into a testable specification of **what** the feature does and **why** — never how it is built.

## Steps

1. Read `.dk/memory/principles.md`. If the input is a file path, read the brief from it; otherwise the input is the description. If the input is empty, ask for a brief and stop.
   - An intent (`.dk/intents/NNN-slug.md`, from `dkify path templates/intent.md`) maps as `/dk-auto` describes: Outcome → why and top-level SCs, Users and situation → actors, Workstreams → stories, "Done when" → SCs, Known answers → `## Clarifications` with `(source: brief)`, Out of scope → Assumptions, plus its `kind:` appendix section. Quote its path and `version` under **Input**, and add the new feature to its `features:` list; change nothing else in it.
2. Choose a 2–4 word kebab-case short name (e.g. `user-auth-flow`).
3. Create the feature:
   ```bash
   dkify --json feature new "<short-name>" [--brief .dk/intents/NNN-slug.md]
   ```
   It prints `{"feature": "NNN-short-name", "dir": ".dk/specs/NNN-short-name", "branch": "…"}` and switches to a new branch of the same name, unless you pass `--no-branch` (only when the user asked to stay on the current branch). In a repo without git it creates no branch and records the feature as active instead — later commands find it without `--feature`. If it exits non-zero, stop and show its message — nothing was written. To renumber or rename one later (never by hand): `dkify feature rename <old> <NNN-slug|slug>`.
4. **Ground it.** Run `dkify --json ground status`; exit 3 means there are no notes yet, and this area's note starts in this run. Read the note files in `.dk/ground/<area>.md` for the areas the brief touches, and the files their facts cite.
   - Take as true only a fact the report lists as neither `stale` nor `unverifiable`, and cite it in the spec by its area note instead of restating it.
   - A `stale` or `unverifiable` fact the spec relies on: re-read its sources, correct the fact and cite it again.
   - Write what you learned about how the system works today into `.dk/ground/<area>.md`, from `dkify path templates/ground.md`, with its sources and the citing rule.
5. Read the template: `dkify path templates/spec.md` prints its location. Write `<dir>/spec.md` from it:
   - **User scenarios** — prioritised stories (P1, P2, P3), each independently testable, each with Given/When/Then acceptance scenarios, plus edge cases.
   - **Requirements** — `FR-001…`, each testable and tagged with the stories it serves; key entities.
   - **Success criteria** — `SC-001…`, measurable and technology-agnostic.
   - **Assumptions** — what you assumed instead of asking.
   - **Clarifications** — empty for a new feature, apart from an intent's Known answers. Never copy another feature's answers here.
   - **Product model** — with `.dk/model/` (skip it without): cite each node the feature changes or relies on as `[model: <area>/<name>]`, or write `no product change`. Run `dkify --json check`, read the other spec for each `model` warning, and say under Assumptions what you reconciled.
6. At most three `[NEEDS CLARIFICATION: …]` markers, only for decisions that change scope, security or UX. Otherwise pick the reasonable default and record it under Assumptions.
7. Create the feature memory: `<dir>/memory/context.md` from `dkify path templates/context.md`, and `<dir>/memory/changelog.md` with one dated entry recording the spec's creation.

## Rules

- Outcomes, not implementations: no stack, APIs, file names or code structure.
- Every requirement maps to at least one story; every story has acceptance scenarios.
- Specific enough that two independent teams would build similar features.
- Never invent scope the brief does not support — put a doubt in Assumptions or a clarification marker.

## Output

```
Specification: <dir>/spec.md   (branch <branch>)
Stories: <n>   Requirements: <n>   Open questions: <n>
Next: /dk-clarify, or /dk-plan if nothing is open.
```

## User input

$ARGUMENTS
