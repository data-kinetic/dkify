---
id: "024"
title: "task verify commits only the task's own changes"
kind: "bugfix"
status: "complete"
owner: "Nick King"
created: "2026-10-24"
updated: "2026-10-24"
version: "1.2.0"
appetite: "one PR"
features: []
---

# Intent: another session's edits never land in, or vanish with, a task's commit

## Outcome

In a shared working tree, `task verify` never takes another session's work. An undeclared edit to an existing file, or any undeclared staged file, changed since `task begin` is named and left alone, on green and on red. A new, unstaged undeclared file (a helper or test the task wrote) is committed with the task, but never removed by a red verify or abandon. An agent whose HEAD moved mid-task has a supported way to carry on: `dkify task rebegin`, not `git reset --soft`.

## Users and situation

When two agent sessions share one checkout, the maintainer wants each task's commit to hold that task's work only, so that review, revert and attribution stay true and neither session destroys the other's edits.

## Current state (verified)

- `taskrun.changes()` counted every tracked change since `pre_sha`, skipping only files already dirty at begin and unchanged (`src/dkify/taskrun.py:320-348` at f4af66f9). A foreign file staged (#754) or edited (#752) after begin went into the commit, and a red verify rolled it back.
- HEAD moved since begin → verify refused and suggested `git reset --soft` (`:784-786`). After that reset, earlier bookkeeping commits came back as differences and were swept into the task commit (#875). There was no supported alternative (#874).

## Behaviour (kind: bugfix)

- **Current:** a foreign edit after begin is committed on green and rolled back on red; HEAD moved → `git reset --soft`.
- **Expected:** a foreign edit or staged file is named in a warning and left exactly as it is; a new unstaged file is committed with the task on green and never removed on red or abandon (it may be another session's; the attempt ref keeps a copy); `task rebegin` adopts the new HEAD and verify judges only the uncommitted work.
- **Unchanged:** declared early writes and dirty-at-begin rules; feature docs commit with the task; undeclared sync-managed files stay out; a row with no declared files and a swarm lane's own worktree commit every change; `[verify] undeclared` is `new` (default), `leave` (every undeclared change left alone) or `commit` (the old sweep).

## Workstreams

### W1. Declared-only commit scope, and task rebegin (P1)

- **Done when:** `test_a_foreign_edit_after_begin_is_neither_committed_nor_rolled_back[staged|unstaged]`, `test_only_foreign_changes_is_an_empty_done_that_keeps_them`, `test_rebegin_adopts_the_new_head_and_verifies_only_uncommitted_work` and `test_rebegin_refuses_rewritten_history` fail on f4af66f9 and pass after; the tests that need the old sweep run with `undeclared = "commit"`.
- **Risk:** medium: it changes the default commit scope. An agent that edits an undeclared existing file now sees a warning and must declare it.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Default `undeclared = "new"`: decided by Nick King, 2026-10-24 (over strict `leave` and the old `commit`) | Nick King | done |
| Core line budget: raised to 20,000 by Nick King, 2026-10-24 (D-20261024-core-line-budget-20000) | Nick King | done |
