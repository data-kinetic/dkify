---
id: "859"
title: "Daily operations get a right-sized plan"
kind: "feature"
status: "ready"
owner: "Nick"
created: "2026-11-16"
updated: "2026-11-16"
version: "1.0.0"
appetite: "one PR"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: daily operations are gated by one open ops brief, not one plan per commit

## Outcome

A repo that does daily operational work (ledger edits, team notes, board reconciliation) creates one `kind: ops`
intent for the day and keeps writing through it. The plan gate accepts that open brief however many commits ago it
was written, and record paths can be exempted by config. A person stops being blocked by the `HEAD~1` cliff that
makes the second commit of the day lose its plan.

## Users and situation

When an operator spends a day correcting records and posting evidence, they want one small brief to cover the day,
so they can keep the records true without writing a feature intent per row.

## Current state (verified)

- `branch_plan_reason` counts an intent only uncommitted or committed since the default branch (on the default
  branch: its upstream, else `HEAD~1`) — `src/dkify/hooks.py`.
- The ops appendix is an environments/access table, which does not describe a day of record edits —
  `src/dkify/share/templates/intent.md`.
- Observed in `data-kinetic/working`: a committed intent stopped gating after the next commit, and each ledger edit
  needed a new intent.

## Workstreams

### W1. An open ops intent is the day's plan (P1)

- **Problem:** the branch rule's commit-distance window blocks the second ordinary commit of a daily-ops day.
- **Do:** accept an existing `.dk/intents/*.md` with `kind: ops` and `status: ready|in-progress` before the git
  window is consulted; leave every other kind unchanged.
- **Don't:** expire the brief by date, or accept draft/done ops intents.
- **Done when:** `test_an_open_ops_intent_plans_the_whole_day` passes and a `done` ops brief still blocks; an ops brief with no workstreams passes `dkify intent check`.
- **Risk:** low; it widens one gate, no writes.

### W2. Record paths are not gated (P1)

- **Problem:** records (`state/**`, `team/**`, `reports/**`) have their own dated protocol and are not code.
- **Do:** `guards.record_paths` globs, empty by default, skipped by the gate with a comment in the defaults.
- **Don't:** exempt source, config or gate files by default.
- **Done when:** `test_record_paths_are_not_gated` passes, and `src/x.py` stays blocked with the same config.
- **Risk:** low; opt-in only.

### W3. The ops appendix is a log (P2)

- **Problem:** the ops template asks for a cluster/database access table on a day that touched only records.
- **Do:** make the ops appendix `## Log (kind: ops)` with dated bullets; accept the old
  `Environments and access (kind: ops)` heading so existing briefs do not fail.
- **Don't:** change the feature/bugfix/refactor/spike appendices.
- **Done when:** `dkify intent create --kind ops` renders the Log section and `test_intent_shape` passes.
- **Risk:** low; legacy heading accepted.

## Constraints

- The hook stays under its 80 ms budget on the common path: the ops scan runs before git, reads only frontmatter.
- No new dependency; `tomllib` config only.
- Every existing plan-gate acceptance test stays green.

## Out of scope

- A command that creates the day's ops brief (`dkify ops start`); the intent command already writes it.
- Retiring `branch` mode for feature branches.

## Known answers

- Why not `guards.plan_gate = off`? It removes the gate for code too; this keeps code gated.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Merge and release | Nick | after the PR is green |

## Verification

- `uv run pytest tests/acceptance/test_plan_gate_branch.py tests/unit/test_intent_shape.py` green.
- In a scratch project: one ops brief, two commits, a `state/` edit unblocked; `src/x.py` blocked after the same commits.

## Open questions

1. Should an ops brief older than a week stop gating? Default: no; closing it is a person's act.
