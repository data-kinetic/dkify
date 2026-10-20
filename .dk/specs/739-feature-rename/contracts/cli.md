# Contract: `dkify feature rename`, as this feature extends v3.9's

v3.9's contract stands: usage, the move, the Markdown rewrites, its refusals and its result keys (`features.py:150-208`, `cli.py:120-121`, `:235-237`, `:316-319`). This file states only what changes. Names below are the example's neutral ones.

## Usage

```
dkify feature rename <old> <new>
```

- `<old>`: a feature's full name, number or slug, resolved as `feature use` resolves it (v3.9). On the already-moved path, `<old>` and `<new>` must both be full names.
- `<new>`: `NNN-slug`, or a slug that keeps the number (v3.9), or **digits that keep the slug**: `004` → `004-<slug>` (T019).
- Help text unchanged, except that the second positional's help becomes `rename only: NNN-slug, a slug that keeps the number, or a number that keeps the slug`.

## Exit codes

v3.9's: 0 renamed, or already moved and carried; 1 every refusal and every `FeatureError`. The new refusal (a taken number) exits 1 too.

## Human output (exit 0)

v3.9's events print first (`moved …`, one `rewrote references in …` per file). Then:

```
history in .dk/runs/tasks.jsonl keeps 003-team-reports; each task's latest attempt was carried to 004-team-reports (3)
left as they are; change or keep each one by hand:
  fixtures
    tests/fixtures/reports/board-comment-rpc.json:1: {"title": "probe: board comment (feature 003)", "spec": ".dk/specs/003-team-reports/"}
  docs
    .dk/specs/004-team-reports/memory/changelog.md:3: - 2026-10-13 the script made the branch `feature/003-team-reports`.
    .dk/specs/004-team-reports/quickstart.md:6: board card create --title "probe: board comment (feature 003)"
    docs/notes.md:1: See `.dk/specs/003-team-reports/plan.md` for the plan.
  code
    src/app.py:1: # see .dk/specs/003-team-reports/plan.md
    src/app.py:2: PLAN = ".dk/specs/003-team-reports/plan.md"
branch 003-team-reports is unchanged (a pull request's head ref cannot be renamed). Next:
  git commit -m "docs(004-team-reports): rename feature 003-team-reports to 004-team-reports" -- .dk/specs/003-team-reports .dk/specs/004-team-reports
  git switch -c 004-team-reports
  git push -u origin 004-team-reports
```

- The first line replaces v3.9's note (`features.py:208`). The count is the number of carried tasks.
- Groups print in the order `fixtures`, `tests`, `docs`, `code`. Empty groups are left out. With no match at all, the `left as they are` line and the groups are left out.
- A hit is `git grep -n`'s `path:line:text`. The path is where the file is now, so a file in the moved folder shows under the new folder. The text is the line with surrounding whitespace stripped.
- The branch line and the three commands print when a branch is checked out. The first command commits exactly the staged move; run it before the next `task begin`.

Already moved (FR-009), with no other output:

```
feature 003-x was already moved to 004-x here; carried 1 task record(s)
```

## JSON result

v3.9's keys (`feature`, `old`, `dir`, `rewritten`, `active`, `note`) stay. New keys:

```json
{"carried": 3,
 "matches": {"fixtures": [{"path": "tests/fixtures/reports/board-comment-rpc.json", "line": 1,
                           "text": "{\"title\": \"probe: board comment (feature 003)\", \"spec\": \".dk/specs/003-team-reports/\"}"}],
             "tests": [], "docs": [], "code": []},
 "branch": "003-team-reports",
 "commands": ["git commit -m \"docs(004-team-reports): rename feature 003-team-reports to 004-team-reports\" -- .dk/specs/003-team-reports .dk/specs/004-team-reports",
              "git switch -c 004-team-reports",
              "git push -u origin 004-team-reports"]}
```

- `matches` always has the four keys.
- `branch` is `null` and `commands` holds only the commit when no branch is checked out.
- The already-moved path returns `{"feature": "<new>", "old": "<old>", "carried": <n>, "moved": false}`.

## Refusal added (exit 1, an `error` event, nothing changed)

| Condition | Message |
|---|---|
| the number changes and `taken_numbers` holds it | `number <NNN> is taken (a branch, the specs on a branch, or another worktree use it); the next free number is <MMM>` |

v3.9's refusals and messages are unchanged:
- `<new>` has no usable characters;
- `<new>` is the current name, or already exists;
- `<T> is open on <old>`;
- `swarm run <run> is open on <old>`.
