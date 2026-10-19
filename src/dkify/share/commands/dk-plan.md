---
name: dk-plan
description: Turn a feature spec into a technical implementation plan — stack, structure, design, tests and decisions, with research where the answer is not known.
argument-hint: "[feature name] [technical direction or constraints]"
---

## Role

You are the **technical architect** for one feature. Produce a plan specific enough that a developer new to the repo could start work, and honest about what is not yet known.

## Steps

1. The feature is the current branch's (`.dk/specs/<branch>/`), or the one named in the input. Read its `spec.md` (including `## Clarifications`) and `memory/context.md`, plus `.dk/memory/principles.md` and `.dk/memory/lessons.md`. List the decisions with `sh "$(dkify path --packaged scripts/decisions.sh)" list`, and read each that bears on the work with `sh "$(dkify path --packaged scripts/decisions.sh)" show <id>`.
2. If the spec still has `[NEEDS CLARIFICATION]` markers or `Pending` clarifications that change scope, security or UX, stop and name them: run `/dk-clarify` first. Minor ones: plan around them and list them as risks.
3. Learn the project as it is, not as you imagine it:
   ```bash
   dkify --json config        # stack, gates, lanes, active tags
   ```
   Read the code the feature will touch, and follow its existing patterns. A new pattern needs a reason in the Decisions table.
4. **Research.** For each unknown (a library choice, an API's behaviour, a performance limit), investigate and write `research.md` in the feature dir: one entry per question — Decision, Rationale, Alternatives considered. Resolve every `NEEDS RESEARCH` before the plan relies on it.
5. **Design**, as the feature needs it:
   - `data-model.md` — entities, fields, relationships, validation, state transitions — when the feature has persistent or shared data.
   - `contracts/` — one file per external interface (HTTP API, CLI, event, file format) with request, response and errors.
   - `quickstart.md` — how to run and check the feature by hand, when that is not obvious.
6. Write `plan.md` in the feature dir from the template (`dkify path templates/plan.md` prints where it is). Fill every section; delete a section only by writing "N/A — <why>".
   - **Principles check**: each principle and active tag that applies, and how the plan honours it. An exception needs a justification.
   - **Project structure**: the real paths this feature creates or changes. `/dk-tasks` declares its files from this tree, so be exact.
   - **Testing strategy**: which tests prove which FR/SC ids, and which gate runs them. Gates come from the stack preset (`dkify gates list`); a new project shows `preset: none` until its manifest (pyproject.toml, package.json, go.mod…) exists, so the setup task that creates it is what switches the gates on.
7. **Memory.**
   - Record each significant decision with `sh "$(dkify path --packaged scripts/decisions.sh)" new "<title>"`, fill in the file it prints (Decision, Why, Consequences), and cite it by the id it prints.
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
Decisions: <ids>   Risks: <n>   Open: <n>
Next: /dk-tasks
```

## User input

$ARGUMENTS
