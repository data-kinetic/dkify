---
id: "021"
title: "A feature lands in one step: its leftovers become phase-labelled issues and its PR merges on green"
kind: "feature"
status: "draft"
owner: "Operator"
created: "2026-11-04"
updated: "2026-11-04"
version: "1.0.0"
appetite: "one stage"
features: []
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: A feature lands in one step: its leftovers become phase-labelled issues and its PR merges on green

## Outcome

`/dk-land` (and `dkify land` under it) is the last step of a feature: every row the feature deferred (a pre-production
checklist row, an open errata row, an unticked pre-merge item) becomes one GitHub issue labelled `pre-launch`,
`launch` or `post-launch` that cites the intent and the spec and carries rationale, instructions and success criteria;
then the branch is pushed, the PR opened or marked ready, enqueued, and watched until it merges, with a bounded fix
loop on red. On 2026-11-04 this was done by hand for feature 019 (issues #24–#33, PR #23); the step is repeatable
only if dkify owns it.

## Users and situation

The developer finishing a feature (Operator, or an agent on his word) after `/dk-checklist` is green. Today they run
`/dk-taskstoissues` for open *tasks*, but deferred *decisions and operations* have no path into the tracker, and the
merge is a hand-run `gh pr merge --auto` plus a watch whose exit code once lied (L-20261104-watch-exit-is-not-the-verdict).

## Current state (verified)

- `/dk-taskstoissues` mirrors open `tasks.md` rows into issues with `dk-task` labels; it never reads
  `common/pre-production-checklist.md`, an errata, or `checklists/pre-merge.md` (its SKILL.md, step 2).
- Labels `pre-launch`, `launch`, `post-launch` exist in `data-kinetic/dk` since 2026-11-04 with descriptions; issues
  #24–#33 are the shape to reproduce: references line, Rationale, Instructions (runbook commands), Success criteria
  as checkboxes, the named person, "nothing applied from CI".
- `main`'s rules: required check `replay (lint, typecheck, test, dkify check)` and a merge queue (ALLGREEN,
  merge-commit method); `gh pr merge <n> --merge --auto` enqueues; the queue's `merge_group` run is the proof the
  publisher reads (feature 007; 019's own-run selection).
- `dkify check` already fails closed on tags and MEMHY; the pre-merge checklist records evidence per item.

## Workstreams

### W1. Leftovers become issues, once (P1)

- **Problem:** deferred rows live in three files and reach the tracker only by hand; nothing stops a row being
  filed twice or an issue drifting from its row.
- **Do:** `dkify land issues [--dry-run]` reads the feature's `checklists/pre-merge.md` (unticked and N/A-with-reason
  items), `common/pre-production-checklist.md` rows that name the feature, and the feature's errata rows whose state is
  not closed; each becomes one issue with a `dk-land:<feature>:<row-id>` marker in the body, the phase label from the
  row (`pre-launch` by default, `launch`/`post-launch` when the row says so), the references line (intent path and
  version, spec stories/FRs, the row's file and id, runbook sections), and the three sections. A row already filed is
  updated in place, never duplicated. The row gains the issue link back.
- **Don't:** create issues for rows owned by another intent (those cite the intent, not a new issue); invent
  instructions the runbook does not hold; paste any secret value.
- **Done when:** `dkify land issues --feature 019-open-work-closeout` run twice produces issues #24–#33's content once
  and prints `10 existing, 0 created` the second time; `dkify land issues --dry-run` prints the plan and `gh issue list`
  is unchanged after it.
- **Risk:** low; `gh` writes only issues and labels.

### W2. Merge on green, with a bounded fix loop (P1)

- **Problem:** landing is hand-run; the watcher's exit code was trusted once and was wrong; a superseded push cancels
  the run being watched.
- **Do:** `dkify land pr` pushes the branch (refusing when `.github/workflows/` changed and the token lacks
  `workflow`), opens the PR or marks the draft ready, enqueues with the repository's merge method, and waits by
  **reading** the PR and its runs (`gh pr view`, `gh run view`, never an exit code), reporting the run id and
  conclusion on the branch's current head only. On a red replay it stops with the failing gate's log path and the
  attempt count; `/dk-land` then fixes with `/dk-debug`, re-verifies locally, pushes once, and resumes — at most three
  rounds, then it stops and hands over. On merge it ticks SC-style items that cite "CI replay" with the run id and
  records the landing sha in feature memory.
- **Don't:** bypass or loosen a ruleset, re-run a failed queue job to get past it, push during a wait, force-push, or
  merge without the person's word when the repository requires a review.
- **Done when:** on a branch whose replay is red, the command stops naming the gate and log; on a green branch the PR
  merges and `memory/context.md` holds the landing sha and the merge-group run id; a test proves the wait reads
  `completed/success` on the head sha and refuses a cancelled run.
- **Risk:** medium; it writes to GitHub and merges on the person's word.

### W3. The command and its harness (P2)

- **Problem:** without a command the two verbs are not a step anyone runs.
- **Do:** `share/commands/dk-land.md` (the skill: checklist green → W1 → W2 → report), rendered into every agent
  harness by `dkify sync`; `AGENTS.md`'s command list gains the line; `/dk-build`'s finish names `/dk-land` as next.
- **Don't:** fold it into `/dk-checklist` or `/dk-taskstoissues`; each keeps one job.
- **Done when:** `dkify sync --check` is clean with the new command, and `dkify --json land --help` lists both verbs.
- **Risk:** low.

## Constraints

- No shell-string execution (`NSHLL`); `gh` is spawned with argument lists. No secret or token in any issue body, log
  or file (`SECRT`, `NOLOG`). Memory stays truthful (`MEMHY`): the landing sha is written once.
- The person's word gates the merge; the command never grants itself authority (principle 7) and never synthesises
  green (principle 8).
- dkify subtree conventions (`packages/py/dkify/AGENTS.md`) apply to the code; the hub's attribution rule to the PR.

## Out of scope

Deploying after the merge (007-alchemy and the updater); GitHub Projects boards; non-GitHub trackers; rewriting
`/dk-taskstoissues`.

## Known answers

- Phase labels and their meanings are fixed: `pre-launch` (before stage is called pre-production), `launch`, `post-launch`.
- The issue body shape is #24–#33's.
- Waiting reads state, never exit codes (L-20261104-watch-exit-is-not-the-verdict); the watched sha must equal the head.
- `gh pr merge --merge --auto` is the enqueue on this repository.

## Decisions only a person makes

- Whether `dkify land pr` may enqueue without a separate "yes" when the ruleset requires no review (default: it asks
  once per run).
- Whether a red queue run (not the replay) is retried by the command or always handed over (default: handed over).

## Verification

- Unit tests for the three readers (checklist, pre-production checklist, errata) and the marker-based idempotence.
- A recorded-`gh` test for the wait: `completed/success` on the head passes; `cancelled`, `in_progress`, or a run on
  another sha refuses.
- `dkify check` and the gates green; `dkify sync --check` clean.

## Open questions

1. Should the phase label be inferred from the row's text, or must every row name its phase? Default: the row names it;
   missing means `pre-launch`.
