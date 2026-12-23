---
id: "004"
title: "Work enters dkify through `dkify intent create`, and an over-sized one is refused"
kind: "feature"
status: "draft"
owner: "Operator / Example"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "two stages"
features: ["004-dkify-intent"]
---

# Intent: the intent verb — one door in, and a gate that refuses what is too big

Reserved as `004-dkify-intent` in `_attic/roadmap.md` (Phase 1, "the tool that runs the rest"), serving plan 002 /
first-light F1. Sourced from that file at `_attic/roadmap.md`. `003-dkify-320-clean-break` cleared the way (the
self-upgrade engine and the marketplace group left, the surface is pinned at 34 verbs); this is the verb the plan calls
the entry point.

## Outcome

When this is done a piece of work enters dkify as `dkify intent create`, in the shape `dk.intent.v1` describes, with a
number nobody has to allocate by hand — and `dkify intent check` refuses one that is too big, too vague or too open,
naming the first violation, so `/dk-auto` cannot plan a 60-wave feature out of a 7,600-word brief. Operator notices because
the next intent costs a command instead of a review, and because 001 would have been refused at the door.

## Users and situation

When Operator (or an agent in his session) has a bounded change, he wants to write it as an intent that is already the right
shape, so he can start planning without first discovering that the brief is three intents wearing one filename. When an
agent is handed "build this issue", it wants the issue turned into a file with verified facts in it, so planning does not
begin by re-reading the repo.

## Current state (verified)

- `dkify` 3.20.1 has no `intent` verb: the parser lists 34 commands and `intent` is not one (`dkify --help`; the
  surface is pinned by `packages/py/dkify/tests/unit/test_command_surface.py`).
- `schemas/` in the hub holds a `README.md` and nothing else — there is no `dk.intent.v1` projection, so no reader or
  writer can validate an intent without importing dkify.
- The template exists and is good: `dkify path templates/intent.md` prints it, and `.dk/intents/README.md` states the
  numbering rule ("the next free number, check every branch, never reuse"). Allocation is a person's job today.
- Sizes of the intents that exist: `001-…monorepo.md` 7,604 words, `002-platform-baseline.md` 1,435,
  `003-dkify-320-clean-break.md` 1,951 (`wc -w`); 001 became 173 tasks and 62 waves.
- `/dk-auto` has no refusal: nothing in `.claude/skills/dk-auto/SKILL.md` mentions `intent check` or an unchecked
  intent, and the dkify hook that would enforce it does not exist (`grep` in `packages/py/dkify/src/dkify/hooks.py`).
- The closest existing machinery is `dkify feature new`, which allocates a spec number, creates the directory and
  switches branch; `config.choice` already enforces closed sets like `guards.plan_gate` and `gates.preset`.
- Plan status: § The entry point fixes four verbs (`create`, `check`, `split`, `submit`), the closed appetite set
  (`one PR` ≤ 600 words, `one stage` ≤ 1,500, `two stages`, `three stages` ≤ 3,000), 1–5 workstreams and ≤ 3 open
  questions, and says first light needs only the four verbs and the budgets.

## Workstreams

### W1. `dkify intent create` and `check` — the door and the shape gate (P1)

- **Problem:** every intent today is a file someone typed from memory of a template, numbered by looking at the
  directory; the sizes above show what that produces. Nothing can say "this brief is too big" before planning starts,
  so the cost of an over-sized brief is discovered 62 waves later.
- **Do:** add `dkify intent create [--kind feature|bugfix|refactor|ops|spike|improve] [--from <issue URL | file |
  finding id>]` that allocates the next free number by the documented rule (working tree plus known branch trees,
  highest + 1), writes `.dk/intents/NNN-slug.md` from the template with only that kind's appendix kept, fills
  `created`/`owner`/`repository`, and seeds `Outcome` and `Current state` from `--from` when given; and
  `dkify intent check [NNN]`, the shape gate: complete frontmatter; `kind` present with its appendix; `appetite` one of
  the closed set with the body inside its word budget; 1–5 workstreams each with Problem, Do, Done-when and Risk; a
  `Done when` that names a command, a test or a person; at most three open questions each carrying a default; and each
  `Current state` fact carrying how it was checked. `check` exits 1 naming the **first** violation and its fix, and 0
  when the intent passes. Put `dk.intent.v1` in `schemas/` as the projection the file must satisfy.
- **Don't:** fork the template — render the packaged one so there is one source; make the budget a config knob in
  first light; validate by importing dkify from the hub (the schema is the seam); teach `check` about workstreams'
  quality beyond the four required fields.
- **Done when:** `dkify --json intent check .dk/intents/001-governed-coding-delivery-monorepo.md` exits 1 and names the
  appetite overrun; `… 002-platform-baseline.md` exits 0; `dkify intent create --kind ops` in a scratch project writes
  `001-<slug>.md` with the ops appendix and no others, and a second run writes `002-`; `dkify --version` still starts
  under 60 ms and the command-surface test names 35 verbs; dkify's suite green on 3.12–3.14.
- **Risk:** medium: a shape gate that is too strict makes people write intents for the linter, and one that is too
  loose proves nothing — the two intents above are the only calibration data.

### W2. `split`, `submit`, and `/dk-auto`'s refusal (P2)

- **Problem:** `check` can say "too big" but not "here is how to cut it", and nothing yet makes the gate binding: a
  session can still plan a file that never passed it. `submit` is the moment an intent stops being a draft.
- **Do:** `dkify intent split NNN` proposes child intents when `check` finds more than five workstreams, more than the
  appetite allows, or workstreams of different risk classes — one intent per shippable group, `depends_on` in the
  frontmatter, the original `superseded_by`, nothing written until the person accepts. `dkify intent submit NNN` runs
  `check`, sets `status: ready`, commits the intent with its id in the message, and prints the `/dk-auto` line (posting
  to a factory when one is connected is later work). Make `/dk-auto` refuse an intent whose `check` has not passed, in
  the skill text and wherever the pipeline can enforce it mechanically.
- **Don't:** invent the factory's trigger (F3); make `submit` a push or a PR; have `split` rewrite an intent that
  already shipped; add a `--force` that bypasses `check`.
- **Done when:** an intent with six workstreams gets a `split` proposal that, once accepted, produces child files each
  passing `check` with `depends_on` set and the parent marked `superseded_by`; `dkify intent submit` on a passing
  intent commits it and prints one `/dk-auto` line, and on a failing one refuses with the same first violation; a
  session that runs `/dk-auto` against an unchecked intent records that it refused (skill text plus the mechanical
  check, with a test for the mechanical half).
- **Risk:** medium: `split` proposes structure a person must accept, and a bad proposal is worse than none; the refusal
  has to work in three agents without a hook that fights the others.

## Constraints

- dkify conventions (`packages/py/dkify/AGENTS.md`): stdlib plus lazy PyYAML, start under 60 ms, `register(sub)` with
  lazy imports, `emit`, named exit codes, a test for every behaviour; no new dependency.
- Green is the hub's `[gates]` and dkify's `ci.yml` on 3.12–3.14; the `test` gate already runs dkify's suite through
  `@dk/dkify`, and the `timing` chapter stays CI's.
- `dk.intent.v1` lives in the hub's `schemas/`; the CLI reads the packaged projection, never the hub tree.
- `/dk-auto` may refuse; it may not silently proceed on a failing intent, and no gate or tag is loosened to make a
  brief pass.
- Nothing secret is committed; no push, PR or deploy without Operator; dkify reaches `data-kinetic/dkify` only at the split
  (intent 012).

## Out of scope

- The factory's trigger and the GitHub App (F3, intent 008): `submit` prints a line, it does not post.
- Agent-friendly intent authoring from a tray, Plane or email, and the template as a catalog item (parked, 005).
- Changing `/dk-specify` beyond taking an intent that has passed `check`, and any rewrite of `001` or `002` to fit the
  new gate — they are the calibration data and their verdicts are the proof.
- The 37-gate cut, the replay budget (005) and everything in `common/parked-items.md`.

## Known answers

- Which verbs → exactly the four in the plan; no `import`, no `list`, no `edit`.
- Appetite closed set and budgets → `one PR` ≤ 600, `one stage` ≤ 1,500, `two stages`, `three stages` ≤ 3,000 words,
  as the plan's § The entry point defines them.
- Where the number comes from → the working tree's `.dk/intents/` plus the trees of known branches, highest + 1, never
  reused; the same rule `.dk/intents/README.md` documents.
- What `check` reads → the file, its frontmatter and its body; it never plans, never edits and never writes.
- Does the template get forked → no; `create` renders the packaged `templates/intent.md`, so a template change reaches
  every kind at once.
- Is the GitHub path a trigger → no; `--from <issue>` is a source for `create`, and the factory's trigger is 008.
- Does the surface pin change → yes: 34 → 35 verbs, one deliberate edit in `test_command_surface.py`, which is the point
  of having pinned it.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Accept `split`'s proposal for an intent that is already written | Operator | W2 done-when |
| Merge the stage PRs | Operator | each stage close |
| Whether `submit` may post to the factory once one exists | Operator | after 008 |

## Verification

- End to end: in a scratch project, `dkify intent create --kind feature --from <file>` writes a numbered intent whose
  `Current state` cites how each fact was checked; `check` is red until the body leaves its budget and green after;
  `split` cuts a six-workstream intent into children that each pass; `submit` commits and prints the `/dk-auto` line;
  `/dk-auto` against an unchecked intent refuses. In the hub, `check` calls 001 over budget and 002 clear, and the
  command surface, the suite and the startup budget are all still green. Operator signs off on the `split` decision;
  everything else is machine-checked.

## Open questions

1. Does the word budget count frontmatter and comments? Matters because `001`'s 7,604 words include a long appendix
   table and `003`'s 1,951 include HTML comments. Default: the body with comments stripped, frontmatter excluded, since
   a budget is about the brief a planner reads.
2. Does `create` commit the file it writes, or leave it for `submit`? Matters because an agent creating seven intents
   in a session should not author seven commits before anyone has judged them. Default: leave it uncommitted;
   `submit` is the only verb that commits.
3. Is a `kind: improve` intent's five-part appendix (Objective, Metric, Baseline, Target, Guard) checked by `check` in
   this intent, or deferred with the numeric gates that are parked? Default: checked as required text only — the
   numbers it wants do not exist until a metric does.
