---
id: "023"
title: "Every intent carries a true status, the folder has one resumable board, and the next intent to start is named"
kind: "feature"
status: "draft"
owner: "Operator"
created: "2026-11-04"
updated: "2026-11-04"
version: "1.0.0"
appetite: "two stages"
features: ["023-intent-lifecycle"]
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: Every intent carries a true status, the folder has one resumable board, and the next intent to start is named

## Outcome

`dkify intent sweep` (and `/dk-intents` around it) is the maintenance lifecycle of `.dk/intents/`: it assesses every
intent against the tree (its features, their landed tasks, stages, blockers, PRs), moves each `status:` to what the
evidence says, writes one readable board with a resume point, names the blockers that hold intents back with the
cheapest path through them, and recommends the next intent to kick off. A session that stops can read the board and
know where to start again. The first run cleans the folder as it stands on 2026-11-04: four intents complete, two in
progress, one finished without a feature, five not started, ten numbers reserved.

## Users and situation

The person or agent resuming work after a pause ("where are we, what next?"), `/dk-auto` and `/dk-build` at their
start and end, and `dkify land` (intent 021) when a feature's last task lands. Today twelve intents exist; ten say
`status: draft` whatever their state, no verb lists them, and the roadmap, the spec folders and the intents disagree
about numbering (features `006` and `007` belong to intents `005` and `006`).

## Current state (verified)

Read on 2026-11-04 at `89f6fb3` with `grep -h '^status:' .dk/intents/0*.md`, `grep -c '^- \[x\] T' .dk/specs/*/tasks.md`,
`cat .dk/specs/001-governed-coding-delivery/stage-status.md`, `gh pr list --state merged` and `cat _attic/roadmap.md`
(the sweep the first run must reproduce):

| Intent | `status:` | Evidence | True state |
|---|---|---|---|
| 001 governed coding delivery | ready | feature `001-governed-coding-delivery`: 162/180 ticked; `stage-status.md`: stages 1–3 ✅, 4–5 ⏳, 6–7 ⛔; T067 and T159 ⏸ on sign-off and scope split | in-progress |
| 002 platform baseline | ready | `features: []`; roadmap "Phase 0: done on branch 002" | complete (no feature) |
| 003 dkify 3.20 clean break | draft | `003-dkify-320-clean-break` 14/14 landed | complete |
| 004 dkify intent | draft | `004-dkify-intent` 26/26 landed | complete |
| 005 replay under six | draft | `006-replay-under-six` 11/12: T001 open (the gate-input digest), T011 ⏸ until ten PRs follow the landing (PRs #19–#34 exist) | in-progress; the hold may already be releasable |
| 006 publish verdict | draft | `007-publish-verdict` 38/38 landed (PR #22) | complete |
| 017 faster CI | draft | no feature | ready |
| 018 CLI/API/Docker/OpenHands | draft | no feature; landed on main 2026-11-04 | ready |
| 019 open-work closeout | draft | `019-open-work-closeout` 14/14 landed (PR #23) | complete |
| 020 retained feature integrity | draft | no feature; the assessment behind it is `common/assessment-2026-11-04-feature-integrity.md` | ready |
| 021 land step | draft | no feature | ready |
| 022 CI/CD throughput | draft | no feature (PR #34) | ready |
| 007–016 | — | reserved rows in `_attic/roadmap.md`; no files | reserved |

- The README's vocabulary is `draft → ready → in-progress → complete`, or `deferred / superseded`; `intent submit`
  sets `ready` and commits; nothing sets the later states (checked: `cat .dk/intents/README.md`,
  `dkify intent --help`, `grep -rn status packages/py/dkify/src/dkify/intents.py`).
- `memory/auto.json` and `stage-status.md` are the two resumable checkpoints dkify already writes; both are per
  feature (checked: `ls .dk/specs/*/memory/auto.json .dk/specs/*/stage-status.md`).
- Intents 018 and 020 were written by Operator as drafts; this sweep does not judge their content, only their state
  (checked: `git log --format=%an -- .dk/intents/018-*.md .dk/intents/020-*.md`).

## Workstreams

### W1. Assess and set status from evidence (P1)

- **Problem:** `status:` is written once and never moves, so the folder cannot answer "what is done".
- **Do:** `dkify intent sweep [--dry-run]` derives each intent's state from the tree: `complete` when every feature
  it lists has every task ticked or deferred with a reason and the feature's PR is merged on the default branch;
  `in-progress` when a feature exists with open rows or an open stage; `ready` when `intent check` is clean and no
  feature exists; `draft` otherwise; `deferred` and `superseded` only by a person. It rewrites `status:` and `updated:`
  in the frontmatter, nothing else, and reports every change with its evidence. Numbering is checked too: a feature
  whose number differs from its intent's is reported with both numbers, never renamed.
- **Don't:** edit any other field or the body; set `complete` on a feature whose PR is unmerged; invent a feature for an
  intent that has none; touch reserved numbers.
- **Done when:** `dkify --json intent sweep --dry-run` on this tree lists the thirteen states in the table above; after
  `sweep`, `grep -h '^status:' .dk/intents/0*.md` shows four `complete`, two `in-progress`, one `complete` for 002 and
  five `ready`; a test plants an unmerged PR and sees the intent stay `in-progress`.
- **Risk:** low; frontmatter edits, reversible.

### W2. One readable board with a resume point (P1)

- **Problem:** nothing in `.dk/` says where to start again; the knowledge is in a person's head or a chat.
- **Do:** `.dk/intents/STATUS.md`, generated by `dkify intent status --write` inside `dk:generated` markers (the
  pattern `dkify sync` uses for `AGENTS.md`), kept out of MEMHY's line budgets but inside its path check: a table (id,
  title, status, kind, appetite, feature, tasks landed/total, stage, blockers, last PR), a **Reserved** list from the
  roadmap, a **Blockers** list (every ⏸/⛔ row and open `memory/blockers.md` entry across features, with its release
  condition), and a **Resume** section: the last sweep's date and sha, the recommended next intent and why, and the
  command to run it. `dkify intent status` without `--write` prints the same as JSON. `/dk-auto` and `/dk-build` read
  and refresh it at start and end; `dkify land` refreshes it when a feature's last task lands.
- **Don't:** keep progress prose there (that stays in feature memory); keep a second copy of the table anywhere.
- **Done when:** `dkify intent status --write` regenerates the file byte-for-byte from the same tree (a test); the
  `dkify check` MEMHY leg passes with every path in it existing; a cold session following only the Resume section
  reaches the right `dkify` command in one step (a recorded walkthrough in the feature's verification).
- **Risk:** low.

### W3. The cleanup path and the next intent (P1)

- **Problem:** a stale folder has holds that may already be releasable and work that is nearly done; nobody computes
  the cheapest order.
- **Do:** the sweep proposes a **cleanup path**: for each in-progress intent, the rows that would complete it, held
  rows whose release condition is now met (T011's ten PRs), and blockers needing a person, ordered by effort
  (ticked tasks remaining, appetite) and by what each unblocks; then a **next intent** recommendation: among `ready`
  intents whose `depends_on` are all complete, the smallest appetite that unblocks the most others, with the reason
  written. On this tree the first run proposes: finish 005's T001 and release T011 (both small, and 017 and 022 depend
  on 005's numbers), mark 002 complete, then start 021 (one stage; 022 and this intent depend on it), then 022 or
  018 by Operator's choice. The recommendation is written into the Resume section and as the report's last line; it is
  never acted on by the sweep itself.
- **Don't:** start, plan or merge anything; reorder the roadmap; recommend an intent whose dependency is unmerged.
- **Done when:** `dkify --json intent sweep` on this tree prints the path above; a test plants a `depends_on` that is
  `in-progress` and sees that intent excluded from the recommendation; Operator signs off the first run's path.
- **Risk:** low.

### W4. The command and the lifecycle hooks (P2)

- **Problem:** without a command and hooks the sweep runs only when someone remembers.
- **Do:** `share/commands/dk-intents.md`: run the sweep, show the board, apply the status changes, open the cleanup
  path as a dated note in the feature memory of each in-progress feature, and end with the next intent; `AGENTS.md`'s
  list gains the line; `/dk-auto` refuses to start an intent the board shows as `complete` or `superseded`; `dkify land`
  calls the sweep after a merge.
- **Don't:** fold the sweep into `/dk-checklist` or `/dk-taskstoissues`; let the command start the recommended
  intent on its own.
- **Done when:** `dkify sync --check` is clean with the command rendered; `dkify --json intent sweep --help` lists the
  flags; a test proves `/dk-auto`'s refusal on a `complete` intent.
- **Risk:** low.

## Constraints

- `MEMHY`: the board is generated and true; a path it names exists; feature memory keeps the prose.
- The sweep reads git and the tree only (no network); `dkify land` supplies PR facts it already has.
- Never rename or renumber: numbering mismatches are reported, not fixed (D-20261102-intent-and-feature-ids-are-registered).
- `TYPED`, `NSHLL`, dkify subtree conventions for the code.

## Out of scope

Rewriting intents' bodies; moving the roadmap into `.dk/`; a GitHub Project mirror; judging the content of 018 and 020.

## Known answers

- Vocabulary: README's six states, unchanged; only `deferred` and `superseded` are set by a person.
- Board location: `.dk/intents/STATUS.md`; checkpoint shape follows `memory/auto.json` (date, sha, next, reason).
- Features `006` and `007` belong to intents `005` and `006` (L-20261103-branch-name-consumes-an-intent-number); the
  board shows both numbers.
- 002 is complete without a feature (roadmap Phase 0).

## Decisions only a person makes

- Mark 002 `complete` or `superseded` (default: complete).
- Release T011's hold now that more than ten PRs followed the landing (default: yes, after the count is shown).
- Whether the sweep may rewrite `status:` unattended inside `/dk-auto` and `dkify land`, or only propose (default:
  rewrite, since every change is evidence-backed and reverted by `git checkout`).

## Verification

- Fixture trees (a complete feature, an unmerged PR, a held row with a met condition, a numbering mismatch) with a test
  per state transition and per board section; negatives paired with controls.
- The first real run's report and board committed as the feature's verification record, signed off by Operator.
- `dkify check` and the gates green; `dkify sync --check` clean.

## Open questions

1. Should `STATUS.md` also list parked items that name an intent as their return trigger? Default: yes, one line each,
   read from `common/parked-items.md`.
