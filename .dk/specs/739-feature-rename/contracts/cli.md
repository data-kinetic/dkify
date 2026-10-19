# Contract: `dkify feature rename`

## Usage

```
dkify feature rename <old> [<new>]
```

- `<old>`: a feature's full name, number or slug, resolved as `feature use` resolves it (`features.resolve`). When `.dk/specs/<old>/` is gone and `<new>`'s folder exists, `<old>` must be the full name (the already-moved path, FR-009).
- `<new>`: a full name `NNN-slug`, or digits that keep `<old>`'s slug (`004` → `004-<slug>`). When omitted, the number is the next free one, as `feature new` picks it, and the slug is kept.
- `--help` text for the second positional: `rename: the new name, or a number that keeps the slug (default: the next free number)`.
- The parser's `action` choices become `new`, `use`, `show`, `rename`. 678's held `feature update` adds `update` to the same list and is unaffected.
- The global `--json` works as for every command.

## Exit codes

| Exit | When |
|---|---|
| 0 | renamed and committed; or the folder was already moved and the records were carried over |
| 1 | `<old>` matches no feature, or several (the `FeatureError` of `features.resolve`, as `feature use`); or the commit failed (the move and the rewrites are undone) |
| 2 | a refusal (below); nothing changed |

## Human output (exit 0)

```
feature 003-engineering-channel-reports -> 004-engineering-channel-reports: committed 1a2b3c4d5e6f (6 references rewritten)
records: 7 attempt(s), 2 full-gates run(s), 1 swarm run(s) now under 004-engineering-channel-reports; active feature: 004-engineering-channel-reports
left as they are; change or keep each one by hand:
  fixtures
    tests/fixtures/eng-reports/workboard-comment-rpc.json:3: "title": "probe: comment RPC (feature 003)",
  tests
    tests/test_reports.py:12: path = '.dk/specs/003-engineering-channel-reports/tasks.md'  (quoted path)
  docs
    .dk/specs/004-engineering-channel-reports/memory/changelog.md:4: - 2026-10-13 — create-new-feature.sh made the branch `feature/003-engineering-channel-reports`.
    .dk/specs/004-engineering-channel-reports/quickstart.md:9: openclaw workboard card create --title "probe: comment RPC (feature 003)"
  code
    src/reports.py:8: PLAN = ".dk/specs/003-engineering-channel-reports/plan.md"  (quoted path)
branch 003-engineering-channel-reports is left as it is: a pull request's head cannot be renamed. For a branch named like the feature:
  git switch -c 004-engineering-channel-reports
  git push -u origin 004-engineering-channel-reports
  then open a new pull request from it and close the old one
other checkouts: after they take this commit, `dkify feature rename 003-engineering-channel-reports 004-engineering-channel-reports` there moves their records
```

- Groups are printed in the order `fixtures`, `tests`, `docs`, `code`. Empty groups are left out. With nothing left to list, the third line is `nothing else names 003-engineering-channel-reports or feature 003`.
- A match's path is where the file is now: a file in the moved folder is shown under the new folder.
- `text` is the line stripped of surrounding whitespace, cut to 160 characters.
- The branch lines appear only when a branch is checked out. They name the branch as it is (it may be any branch, not only `<old>`).

Already moved (FR-009):

```
feature 003-engineering-channel-reports was already moved to 004-engineering-channel-reports here; nothing to commit
records: 7 attempt(s), 2 full-gates run(s), 0 swarm run(s) now under 004-engineering-channel-reports; active feature: 004-engineering-channel-reports
```

followed by the same `left as they are` block.

## JSON result

```json
{"event": "result",
 "feature": "004-engineering-channel-reports",
 "from": "003-engineering-channel-reports",
 "moved": true,
 "commit": "1a2b3c4d5e6f…",
 "rewritten": [{"path": ".dk/specs/004-engineering-channel-reports/spec.md", "line": 3}],
 "records": {"attempts": 7, "full_gates": 2, "swarm_runs": 1, "active": "004-engineering-channel-reports"},
 "matches": {"fixtures": [{"path": "tests/fixtures/eng-reports/workboard-comment-rpc.json", "line": 3,
                           "text": "\"title\": \"probe: comment RPC (feature 003)\",", "quoted": false}],
             "tests": [], "docs": [], "code": []},
 "branch": "003-engineering-channel-reports",
 "commands": ["git switch -c 004-engineering-channel-reports", "git push -u origin 004-engineering-channel-reports"]}
```

- `moved` is false and `commit` null on the already-moved path.
- `records.active` is the recorded active feature afterwards, or null when the rename did not set it.
- `matches` always has the four keys.

## Event

`feature.rename`, message `feature <old> -> <new>` (plus `: committed <sha12>` when committed), fields `feature` (new), `renamed_from`, `commit`, `moved`.

## Refusals (exit 2, an `error` event, nothing changed)

| Condition | Message |
|---|---|
| `<new>` is not `NNN-slug`, or equals `<old>` | `'<new>' is not a new feature name: give NNN-slug, or a number that keeps the slug` |
| `.dk/specs/<new>/` exists | `<new> is taken: its folder exists here` |
| the number changes and `taken_numbers` holds it | `number <NNN> is taken (a branch, the specs on a branch, or another worktree use it); the next free number is <MMM>: dkify feature rename <old> <MMM>` |
| no git | `feature rename needs git: it moves the folder with git mv and commits the rename` |
| tracked files changed (`git status --porcelain --untracked-files=no` not empty), on either path | `<n> tracked file(s) have uncommitted changes; commit or stash them, then rename` |
| a task is open in this checkout | `<T> is open in this checkout (feature <f>): finish it with dkify task verify <T> or dkify task abandon <T> first` |
| a swarm run of `<old>` is `prepared` | `swarm run <run> of <old> is still out (wave <w>): dkify swarm merge --run <run> or dkify swarm abort --run <run> first` |

## Commit failure (exit 1)

`the rename's commit failed: <git error>; the folder and the rewritten files are back as they were`. The records are not touched, because they are carried over only after the commit.

## Commit

- Paths: `.dk/specs/<old>`, `.dk/specs/<new>`, and the tracked files rewritten outside the folder. When the folder held no tracked file, it was moved with `os.rename` and both folder paths are left out; with no tracked file rewritten either, there is no commit and `commit` is null. No `git add`: the pathspec commit takes their working-tree contents and leaves untracked and other staged files out (research R2).
- Message: `docs(<new>): rename feature <old> to <new>`, a blank line, and the attribution trailer when `attribution = "dkify"`. `--author` comes from the attribution when set.
- Through `taskrun.git`, so commit hooks run in their own process group.
