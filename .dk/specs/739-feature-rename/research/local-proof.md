# Local proof: 739-feature-rename (T013)

Run 2026-10-21 on the head after `origin/main` (v3.10.0) was merged at 33558d36.

## Full gates

`PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run --frozen dkify gates run`, once, on the clean committed head cc3b36f1:

```
  gate pytest       pass         351.2s
full-gates record for cc3b36f19ccf: pass
gates: pass
exit 0
```

The record covers the merge, so `dkify tasks` no longer says NOT VERIFIED (#708). T013's own `task verify` runs the pytest gate once more.

## Core budget

`src/dkify` is 15,304 non-blank Python lines against `CORE_LINES = 15350` (main raised it with v3.10.0); `test_core_line_budget` passes. `main` is 15,303, so this feature nets +1: T015 −8, T016 +1, T019 +4, T020 −21, T017 +11, T018 +14 (`research/trim-pass.md`). On the budget in force when the rows ran (15,100) the branch was at 15,100 after T018, with nothing to spare.

## Hook paths

`grep -n "features.rename\|rename(" src/dkify/hooks.py src/dkify/nudge.py` prints nothing: no hook module calls `features.rename`.

## quickstart.md, by hand

In a scratch repository (the example's neutral names). The commands are the quickstart's; the output is pasted unchanged except for line cuts at 230 characters.

```
feature 001-team-reports: .dk/specs/001-team-reports (branch 001-team-reports)
T001 green: committed 37bd0b688049 (1 file(s), ticked)
done: T001 committed as 37bd0b688049. next: `dkify task begin <next task>`
$ dkify feature rename 001 002
moved .dk/specs/001-team-reports to .dk/specs/002-team-reports
rewrote references in .dk/specs/002-team-reports/memory/changelog.md
rewrote references in .dk/specs/002-team-reports/spec.md
rewrote references in .dk/specs/002-team-reports/tasks.md
active feature: 002-team-reports
history in .dk/runs/tasks.jsonl keeps 001-team-reports; each task's latest attempt was carried to 002-team-reports (3)
left as they are; change or keep each one by hand:
  fixtures
    tests/fixtures/reports/board-comment-rpc.json:1: {"title": "probe: board comment (feature 001)", "spec": ".dk/specs/001-team-reports/"}
  docs
    .dk/specs/002-team-reports/memory/changelog.md:3: - the script made the branch `feature/001-team-reports`.
    .dk/specs/002-team-reports/quickstart.md:4: board card create --title "probe: board comment (feature 001)"
    .dk/specs/002-team-reports/spec.md:3: **Feature**: `002-team-reports`   **Branch**: `001-team-reports`
    docs/notes.md:1: See `.dk/specs/001-team-reports/plan.md`.
branch 001-team-reports is unchanged (a pull request's head ref cannot be renamed). Next:
  git commit -m "docs(002-team-reports): rename feature 001-team-reports to 002-team-reports" -- .dk/specs/001-team-reports .dk/specs/002-team-reports
  git switch -c 002-team-reports
  git push -u origin 002-team-reports
exit 0
$ git status --short
RM .dk/specs/001-team-reports/memory/changelog.md -> .dk/specs/002-team-reports/memory/changelog.md
R  .dk/specs/001-team-reports/quickstart.md -> .dk/specs/002-team-reports/quickstart.md
RM .dk/specs/001-team-reports/spec.md -> .dk/specs/002-team-reports/spec.md
RM .dk/specs/001-team-reports/tasks.md -> .dk/specs/002-team-reports/tasks.md
$ git diff --cached --name-only -- tests docs
$ head -3 spec.md
# Feature specification: reports

**Feature**: `002-team-reports`   **Branch**: `001-team-reports`
$ git branch --show-current
001-team-reports
$ dkify tasks
002-team-reports
ID     STATE            PH  DESCRIPTION                                      WHY
T001   landed            1  One                                              ticked
T002   runnable          1  Two
T003   held              1  Three                                            blocked — att

3 tasks: 1 landed, 1 runnable, 1 held
done: T002 committed as 5db5f39af9b2. next: `dkify task begin <next task>`
$ tail -1 tasks.jsonl
{"schema": "dk.task-attempt.v1", "ts": "2026-10-21T03:50:15+0200", "feature": "002-team-reports", "task": "T002", "attempt": 2, "run_id": "20261021T035015-2ee7a8", "agent": "claude", "lane": "mid", "o
renamed_from lines: 3
--- refusal
number 003 is taken (a branch, the specs on a branch, or another worktree use it); the next free number is 004
exit 1
```

Read against the quickstart's expectations:
- the fixture is listed under `fixtures`; the changelog line, the quickstart command, the `**Branch**:` value of the spec and `docs/notes.md` under `docs`; then the branch line, the commit and the two branch commands;
- `git diff --cached --name-only -- tests docs` is empty, so nothing outside the folder was changed;
- the spec says `**Feature**: \`002-team-reports\`   **Branch**: \`001-team-reports\``;
- after the commit, `dkify tasks` names `002-team-reports` with T001 landed, T002 runnable and T003 held, and T002's verify records attempt 2 under the new name;
- three lines carry `renamed_from` (T001, T002 and T003, once each);
- the taken number is refused with exit 1 and names the next free number.
