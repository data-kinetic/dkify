# Work intents and feature plans

An intent is the brief a piece of work starts from: the outcome, why it matters, and the limits it must respect. It lives in `.dk/intents/NNN-descriptive-slug.md`, for example `001-public-readiness.md`. `/dk-auto` (the whole planning pipeline) or `/dk-specify` (the spec alone) turns it into a feature under `.dk/specs/<feature>/`; the feature's implementation plan stays in `.dk/specs/<feature>/plan.md`, written by `/dk-plan`. `dkify init` creates `.dk/intents/README.md`; `dkify path templates/intent.md` prints the template.

## Numbering

The numeric prefix is a positive decimal padded to at least three digits; the slug is meaningful lowercase kebab-case, with dates and versions inside the document. Before creating a brief, inspect IDs in the working tree and known local/remote branch trees (`git for-each-ref`, then `git ls-tree -r --name-only <ref> -- .dk/intents`). Fetch current refs when available and report unavailable refs. Choose highest known ID +1, starting at 001; never overwrite a file. Recheck against the target before merge. If parallel work chose the same ID, renumber the unmerged intent and its references; merged IDs stay stable.

Number allocation and metadata are authoring conventions; there is no numbering command, distributed lock or runtime metadata validator. The branch guard recognizes numbered names for current-branch work; unrelated intents already on main, README, malformed names and deleted documents do not count. An `ops` intent with `status: ready` or `in_progress` counts for the whole day, however many commits ago it was written — the day's plan, closed when the work is. `guards.record_paths` exempts record globs (`state/**`, `team/**`, `reports/**`) from the gate entirely. Existing `.dk/plans/*.md` remains supported for older consumers. New authoring uses intents. Declared intents commit with task work; undeclared scratch intents remain outside the task.

## Frontmatter

```yaml
---
id: "001"                 # matches the filename
title: "Prepare a public repository"
kind: "feature"           # feature | bugfix | refactor | ops | spike
status: "draft"           # draft | ready | in-progress | complete | deferred | superseded | imported
owner: "Maintainer or team"
created: "2026-10-21"
updated: "2026-10-21"
version: "1.0.0"          # the document revision, not a tool or release version
appetite: "one stage"     # the budget, not an estimate
features: []              # filled by /dk-auto or /dk-specify
---
```

Keep `created` fixed; update `updated` and `version` when revising scope. `imported` marks migrated work whose completion has not been reverified. Optional: `supersedes`, `superseded_by`, `repository`, `baseline`, `sources`, `legacy_path`.

## Sections and what planning derives from them

| Section | Write | Becomes |
|---|---|---|
| Outcome | 2–4 sentences: what is true afterwards, who notices | the spec's why and top-level success criteria |
| Users and situation | "When …, <who> wants to …, so they can …" | the spec's actors and story framing |
| Current state (verified) | facts with how each was checked; cite `.dk/ground/` | research and plan context, so nothing is re-discovered |
| Workstreams | one per shippable piece: Problem, Do, Don't, Done when, Risk | a prioritised story each; "Done when" becomes success criteria and verification tasks |
| Constraints | checkable rules: data, access, delivery, gates | plan constraints; a violation is a critical `/dk-analyze` finding |
| Out of scope | tempting things not to do | what `/dk-analyze` flags as scope creep |
| Known answers | questions planning would ask, answered | clarifications marked `source: brief`, not assumptions |
| Decisions only a person makes | decision, who, when | `/dk-stage` operator sign-offs and `/dk-build` stop points |
| Verification | the end-to-end proof and who signs off | whole-effort success criteria and checklist evidence |
| Open questions | at most three, each with a default | `[NEEDS CLARIFICATION]` markers or recorded assumptions |

`kind:` keeps one appendix section and the others are deleted:

| kind | Section | Adds |
|---|---|---|
| feature | none | |
| bugfix | Behaviour: Current, Expected, Unchanged, Candidate causes | a failing-first test per Current/Expected pair; a regression requirement per Unchanged line |
| refactor | Unchanged behaviour | the behaviour that must not move, as requirements |
| ops | Log | dated bullets: what changed, with the command and output that prove it; an optional Access section |
| spike | Question and exit | `research.md` answering the question; no tasks unless asked |

## Writing one

1. Have the agent investigate first and fill in Current state with facts it checked (commands, URLs, versions, issue/PR numbers). Correct anything wrong before going on.
2. Write the outcome, workstreams, constraints and person-only decisions in your own words. Facts and outcomes, not the "how": that is planning's job.
3. Run `/dk-auto .dk/intents/NNN-slug.md` (in Codex, `$dk-auto`), review the clarifications it recorded as assumptions, then `/dk-stage init` and `/dk-build`. It stops for anything under "Decisions only a person makes".

The intent stays the brief. The agent records its path and version in feature memory and adds the feature to `features:`; progress, evidence and completion notes go in the feature's memory and verification files, not appended to the intent.

## Retired working inputs

Root `briefs/` and `_research/` were removed from the current tree at the owner's request. Historical feature specs/checkpoints keep their original source paths; retrieve those inputs from baseline `e8fa348e79eab9cd6c6adf31071e58a026b08289` as described in [the development guide](development.md#historical-inputs). Future work briefs belong in numbered intents. Local agent/editor/diagram outputs are ignored; packaged agent templates remain tool source. This cleanup does not erase Git history or provide public-visibility clearance.
