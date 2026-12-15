---
id: "001"
title: "<the outcome in a few words>"
kind: "feature"
status: "draft"
owner: "<name or team>"
created: "<YYYY-MM-DD>"
updated: "<YYYY-MM-DD>"
version: "1.0.0"
appetite: "<the budget, not an estimate: e.g. one PR, one stage, ~3 PRs>"
# Optional Factory ranking fields. Record the evidence under ## Pre-review.
# complexity: M  # S, M or L
# value: 2       # customer value from 1 to 3
# impact: 2      # market impact from 1 to 3
# now: true      # only a person may set this flag
features: []
---

<!--
.dk/intents/NNN-descriptive-slug.md: the brief for /dk-auto or /dk-specify. How to number, fill and run it:
.dk/intents/README.md (`dkify init` writes it). kind: feature | bugfix | refactor | ops | spike.
Keep the sections for your kind from the appendix at the end and delete the rest, with every comment.
Write facts and outcomes; leave the "how" to planning. Progress belongs in the feature's memory, not here.
-->

# Intent: <one line: the outcome, not the activity>

## Outcome

<2–4 sentences: what is true when this is done that is not true now, and who notices.>

## Users and situation

<Who this is for and the moment they hit it: "When <situation>, <who> wants to <motivation>, so they can <outcome>.">

## Current state (verified)

<Facts, each with how it was checked (command, URL, issue/PR number). Cite `.dk/ground/<area>.md` for a fact it
already holds fresh instead of restating it. Unverified beliefs go under Open questions.>

## Workstreams

<One block per independently shippable piece, in priority order. Each becomes a user story.>

### W1. <title> (P1)

- **Problem:** <what is broken or missing, for whom; evidence: links, logs, exact error text>
- **Do:** <the change in outcome terms; name PRs to reuse or replace>
- **Don't:** <tempting changes out of bounds here>
- **Done when:** <checkable: a test that fails today and passes after, a command and its output, a person's sign-off>
- **Risk:** <low | medium | high, and why: "touches auth", "prod data", "cross-repo">

## Constraints

<Non-negotiable, concrete and checkable: data, access, delivery, the commands that define green, compatibility.>

## Out of scope

- <what this must not do, even if it looks related>

## Known answers

- <question planning would ask → the answer>

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| <e.g. merge, promote to production, spend money, rotate credentials> | <name> | <…> |

## Verification

- <the end-to-end proof once every workstream is done, and who signs off>

## Open questions

1. <at most three, each changing scope, security or UX: the question, why it matters, the default if unanswered>

<!-- Appendix: keep the sections for your kind, delete the others. -->

## Behaviour (kind: bugfix)

- **Current:** <steps to reproduce and what happens; quote the error>
- **Expected:** <what should happen instead>
- **Unchanged:** <what must keep working exactly as now; each becomes a regression check>
- **Candidate causes (confirm before fixing):** <hypotheses; reproduce first>

## Unchanged behaviour (kind: refactor)

- <the observable behaviour that must not move, and the tests or commands that prove it>

## Log (kind: ops)

- <HH:MM — what changed — the command and its output that prove it>

## Access (kind: ops, optional)

<the systems the agent may reach and what it must not touch; omit when no system is involved>

## Question and exit (kind: spike)

- **Question:** <the decision this research unblocks>
- **Exit when:** <the evidence that answers it, or the time box: whichever comes first>
