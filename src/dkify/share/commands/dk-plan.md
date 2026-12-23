---
name: dk-plan
description: Turn a feature spec into a technical implementation plan — stack, structure, design, tests and decisions, with research where the answer is not known.
argument-hint: "[feature name] [technical direction or constraints]"
---

## Role

You are the **technical architect** for one feature. Produce a plan specific enough that a developer new to the repo could start work, and honest about what is not yet known.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read its `spec.md` (including `## Clarifications`) and `memory/context.md`, plus `.dk/memory/principles.md`, `.dk/memory/decisions.md` and `.dk/memory/lessons.md`. Standalone briefs belong in `.dk/intents/NNN-descriptive-slug.md` using `dkify path templates/intent.md`; this command writes the feature's `plan.md`, keeping its source intent intact.
2. If the spec still has `[NEEDS CLARIFICATION]` markers or `Pending` clarifications that change scope, security or UX, stop and name them: run `/dk-clarify` first. Minor ones: plan around them and list them as risks.
3. Learn the project as it is, not as you imagine it:
   ```bash
   dkify --json config        # stack, gates, lanes, active tags
   ```
   Read the grounding notes first: `dkify --json ground status`, then `.dk/ground/<area>.md` for the areas the feature touches. Take as true only a fact the report lists as neither `stale` nor `unverifiable`; re-read the sources of any other fact before relying on it. Then read the code the feature will touch, and follow its existing patterns. A new pattern needs a reason in the Decisions table.
   Write what the plan learned about existing behaviour back into `.dk/ground/<area>.md` (from `dkify path templates/ground.md`), with its sources and the citing rule.
   With `.dk/model/` (skip it without), read `dkify model show <area>` for the nodes the spec cites.
4. **Research.** For each unknown (a library choice, an API's behaviour, a performance limit), investigate and write `research.md` in the feature dir: one entry per question — Decision, Rationale, Alternatives considered. Resolve every `NEEDS RESEARCH` before the plan relies on it.
5. **Design**, as the feature needs it:
   - `data-model.md` — entities, fields, relationships, validation, state transitions — when the feature has persistent or shared data.
   - `contracts/` — one file per external interface (HTTP API, CLI, event, file format) with request, response and errors.
   - `quickstart.md` — how to run and check the feature by hand, when that is not obvious.
6. Write `plan.md` in the feature dir from the template (`dkify path templates/plan.md` prints where it is). Fill every section; delete a section only by writing "N/A — <why>".
   - **Principles check**: each principle and active tag that applies, and how the plan honours it. An exception needs a justification.
   - **Project structure**: the real paths this feature creates or changes. `/dk-tasks` declares its files from this tree, so be exact.
   - **Evidence, not just work**: where the spec asks for something that may already exist (an intent a PR delivered, a requirement an earlier stage satisfied), run the check before planning a row for it. A check that already passes becomes a line here, not a `[intent:verify]` task with an empty diff.
   - **Testing strategy**: which tests prove which FR/SC ids, and which gate runs them. Gates come from the stack preset (`dkify gates list`); a new project shows `preset: none` until its manifest (pyproject.toml, package.json, go.mod…) exists, so the setup task that creates it is what switches the gates on.
7. **Memory.**
   - Append each significant decision to `.dk/memory/decisions.md` (id `D-YYYYMMDD-<slug>`: today's date and a short kebab slug, so parallel branches never collide; an existing `D###` keeps its id, never renumber it).
   - If the plan relies on a constraint that should be enforced mechanically (no secrets in logs, a frozen contract), propose a tag to the user — `/dk-constitution` adds it. Do not activate tags silently.
   - Merge key constraints and decisions into `memory/context.md` (keep what is there) and append a dated entry to `memory/changelog.md`.

## Rules

- Every technology choice has a rationale and the alternatives it beat.
- The data model covers every entity in the spec; the contracts cover every interaction in the stories.
- Plan the simplest thing that meets the spec. No speculative layers, flags or abstractions.
- Never change `spec.md` here, except to note a contradiction you found — then tell the user.

## Output

```
Plan: <dir>/plan.md
Also: research.md, data-model.md, contracts/<n files>, quickstart.md   (those written)
Decisions: <D-ids>   Risks: <n>   Open: <n>
Next: /dk-tasks
```

## User input

$ARGUMENTS
