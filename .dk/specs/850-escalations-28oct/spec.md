# Feature specification: The owner's 28 Oct escalations

**Feature**: `850-escalations-28oct`   **Branch**: `850-escalations-28oct`   **Created**: 2026-10-29
**Input**: the escalations Rocksteady opened for the owner on 2026-10-28. This feature carries them in one
place, one row per issue, so none is lost between planning sessions. Rows 1, 4, 6 and 7 are built on this
branch; rows 2 and 8 are built in part (the workflow identity); rows 3 and 5 are recorded for triage only.
Each row keeps its GitHub issue as the record of its ask.

## Escalations

One row per issue. Row order is the order this feature works them, not the order they were opened.

| Row | Issue | Escalation | Why it matters | State |
| --- | --- | --- | --- | --- |
| 1 | [#918](https://github.com/data-kinetic/dkify/issues/918) | `task verify`'s red hint runs `git checkout <attempt-ref> -- .`, which restores every path in the attempt tree | It silently reverted two uncommitted edits outside the task on 2026-10-25 (feature 849 T003): a `tasks.md` row and a protected `spec.md` edit. The hint must restore only the attempt's own files. | Done — T001 |
| 2 | [#899](https://github.com/data-kinetic/dkify/issues/899) | Agents do their GitHub work (pushes, PRs, comments, merges) through whatever `gh` account is active — in practice the owner's — so nobody can tell who did the work, an agent PR cannot be approved by the person who "authored" it, and the `dkify@datakinetic.com` commit author is refused at squash merge | An agent identity (`[github] agent_account`, a named approver) is the only way a human approval gate can exist on GitHub | Partly done — T005 ships the workflow identity; the local-`gh` half (`[github] agent_account`, a named approver) is Recorded only |
| 3 | [#912](https://github.com/data-kinetic/dkify/issues/912) | There is no local activity feed of what dkify is doing; external exporters scrape agent transcripts instead | dkify is the harness, and its own `dk.run.v3` / `task.usage` records already say which task ran, which gate failed and whether it was verified. An opt-in sink over those records names the repo and task instead of counting the work twice | Recorded only — T007 rules the feed's source; no feed is built |
| 4 | [#916](https://github.com/data-kinetic/dkify/issues/916) | Builds must move forward automatically unless a repo or machine opts out; this replaces #901's per-repo pins (feature 849, PR #908) | The owner judged pins problematic all round. Needs the owner's four decisions (channel, automatic CI bumps, a release of warning before a default flips, temporary holds for dk-os and dkav3) before it can be planned | Partly done — T006 (the policy) and T008 (the session-start trigger); feature 849's pins still win and the CI follow-up is owed |
| 5 | [#917](https://github.com/data-kinetic/dkify/issues/917) | dkify reports versions and applies rollouts for a DK-OS update broker; the broker itself is DK-OS's | Keeps the broker optional (principle 6): dkify's side is a client contract only. Depends on #916 and is post-launch | Recorded only — T007 rules the broker contract; nothing is built here |
| 6 | [#920](https://github.com/data-kinetic/dkify/issues/920) | `install.sh` printed `dkify setup failed` when two registered projects refused to sync, although the install had worked | One peer project's refused state must not turn a good install into a failure: a per-project summary, "N projects need attention", and a non-zero exit only when asked. Also: `dkify doctor` should explain the invalid ownership record and the repair. | Partly done — T003; `dkify doctor` explaining the invalid ownership record and its repair is owed |
| 7 | [#936](https://github.com/data-kinetic/dkify/issues/936) | Two concurrent tasks' verifies both commit the shared ledger (`tasks.md`, `memory/build.json`), so merging two clean lanes conflicts on exactly those paths | The verify that proved a task is no longer the thing that records it, and the host re-derives the ledger outside dkify. Reported from dk-os feature 008 | Partly done — T004; `memory/build.json` is still committed by verify and owed |
| 8 | [#937](https://github.com/data-kinetic/dkify/issues/937) | Nothing in the workflow selects the bot GitHub account, so dkify-opened PRs are authored by the owner and cannot satisfy their own required-approval rule (422 "Review Can not approve your own pull request") | The bypass paths (admin merge, ruleset exemption) are forbidden, so PRs sat `BLOCKED / REVIEW_REQUIRED`; doctor should name the identity that would author a PR. Same root as #899, reported from dkify-runner | Partly done — T005 ships the workflow identity; doctor naming the authoring identity is Recorded only |

## User scenarios

### US1 — A red verify's hint touches only the attempt's files (P1, row 1, #918)

An agent runs `dkify task verify`, a gate fails, and the tree is rolled back to the task's base. The printed
next line names a command that brings the attempt back. That command restores the task's own changed files
(the paths in the attempt ref, or the attempt's `diff-at-failure.patch` when it created new files). It leaves
every other path alone: a tracked file someone edited and did not commit, a file the rollback kept as
protected, another session's file.

**Why this priority**: the old hint (`git checkout <ref> -- .`) takes the whole attempt tree, which is the
task base plus the task's files. Running it reverted two uncommitted edits outside the task on 2026-10-25,
without a word.

**Independent test**: a repo with an unrelated tracked file edited but not committed. Begin a task, change one
of its declared files, make a gate fail, then run the command the red hint printed. The command exits 0, the
task's file holds the attempt's content, and the unrelated file still holds its uncommitted edit.

**Acceptance scenarios**:

1. **Given** an unrelated tracked file with an uncommitted edit, **When** the hint's command runs after a red
   verify, **Then** that edit is still there and the file is still listed as modified.
2. **Given** the same red verify, **When** the hint's command runs, **Then** each file the attempt changed
   holds the attempt's content.
3. **Given** an attempt that created a new file, **When** the hint's command runs, **Then** the new file is
   back with its content without applying anything to paths outside the attempt.

## Functional requirements (row 1)

- FR-001: the red hint never runs a git command that restores every path in a tree; it names the attempt's
  own paths, or the attempt's patch.
- FR-002: the command restores the task's saved paths from the attempt ref; for an attempt with new files it
  applies `.dk/runs/<run>/diff-at-failure.patch` (#902 made the patch carry new files).
- FR-003: protected paths and paths that are not part of the attempt are never named.

## Out of scope

Not built on this branch: the activity feed of #912 (row 3); the consumer side of the broker contract in #917 (row 5, whose client contract T007 rules); and the local-`gh` half of #899 and #937 (`[github] agent_account`, doctor naming the identity that would author a PR). Each keeps its GitHub issue as the record of its ask.

## Success criteria

- SC-001: with an unrelated dirty file, a red verify followed by the printed command leaves that file's
  content and status unchanged (test in `tests/acceptance/test_red_path.py`).
- SC-002: no hint text in dkify still says `git checkout <ref> -- .`, and `git restore --source=` appears
  with the attempt's paths.
