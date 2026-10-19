# Research: 739-feature-rename

Every line number is at 07e8476b (`678-merged-head-gates`, PR #750: 3.8.1 plus #739, #749 and #750). The spikes ran on 2026-10-20 in throwaway repositories outside this one, with git 2.39 (Apple).

## R1 — What dkify keeps under a feature's name

**Question**: in 3.8.1 there is no graph adoption. What does a renamed folder lose, and what must a rename carry over?

**Finding**: `tasks.md` is read directly (`tasks.py`), so nothing is "adopted". But five kinds of per-checkout record key on the folder's name, and six readers use them:

| Record | Where | Readers | If the folder is renamed by hand |
|---|---|---|---|
| Task attempts, `feature` | `.dk/runs/tasks.jsonl` (`runlog.py:95-120`) | `state.fold` via `runlog.latest_by_task` (`state.py:134-199`); `taskrun._record` attempt count (`taskrun.py:568`); `gates.merged_head` (`gates.py:572-573`); `report.review`/`log_digest` (`report.py:241-378`); `nudge` (`nudge.py:92`); `swarm.lanes` (`swarm.py:186`, `:678`) | A `blocked` task shows runnable, an `awaiting_merge` task runs again, the attempt count restarts at 1, and #708's flag goes silent (no runs means no flag, `gates.py:575-577`) |
| Full-gates runs, `feature` | `.dk/runs/full-gates.jsonl` (`gates.py:551-563`) | `gates.merged_head` (`gates.py:571`) | The red run that keeps NOT VERIFIED is no longer seen |
| Swarm run manifests, `feature` | `.dk/runs/<run>/swarm.json` (`swarm.py:116-129`, `:524`) | `swarm.prepare` (`swarm.py:439-442`, `:516`); `swarm.unverified` (`swarm.py:714-716`) for `tasks`, `stage close` and the dashboard; `features.lane_feature` (`features.py:49-63`) | An `unverified` run's NOT VERIFIED line goes silent; wave numbering restarts at 1 |
| Open task pointers, `feature` | `.dk/runs/current/<T>.json` (`taskrun.py:270-288`, `:521-522`) | `task verify` loads the row from `snap["feature"]` (`taskrun.py:764-766`) | `task verify` fails: the snapshot names a folder that no longer exists |
| Active feature | `.dk/runs/active-feature` (`features.py:30-69`) | `features.active`, so every command without `--feature`, and the plan gate (`hooks.py:482-506`) | On the old branch, the branch no longer names a feature and the recorded one is gone, so every command stops with "not a feature branch" |

These are history, not records, and stay as they are: `events.jsonl` (what happened, under the name of the day), `nudges.jsonl` (`nudge.py:184` only de-duplicates held nudges, so the worst case is one repeated nudge), `jev.jsonl` (pre-#546, read only by `report`), and the bundles of finished attempts (`<run_id>/snapshot.json`, `invocation.json`).

The 3.x sqlite store (`.dk/dkify.sqlite`) is not read by 3.5 and later. `adopt.py:48` only removes it, and Nick's #743 retires `adopt` itself. Nothing in this feature depends on adopt.

**Decision**: the rename carries over attempts, full-gates runs, swarm manifests and the active feature. It refuses while a task pointer is open, and while a swarm run is `prepared`, because its lanes hold worktrees on the old folder. History files stay as they are. This is FR-006, FR-007 and FR-011.

**Alternatives considered**: refuse a rename while the feature has any record (useless: every feature in progress has attempts); rewrite the history files too (rewrites what happened, which is the issue's own complaint).

## R2 — Moving the folder with git, and committing exactly the move

**Question**: does `git mv` take untracked files in the folder with it? Can one commit hold exactly the move and the rewritten tracked files, and nothing the person had staged or left untracked?

**Spike** (three throwaway repositories):
- `git mv .dk/specs/003-eng .dk/specs/004-eng` renames the directory on disk. Untracked files (`memory/build.json`) and ignored files (`x.log`) move with it. The index records the tracked files under the new path.
- `git commit -q -F - -- .dk/specs/003-eng .dk/specs/004-eng doc.md`, after the move and the rewrites and with no `git add`, does this:
  - it commits the deletion, the new paths with their rewritten contents, and `doc.md`;
  - it leaves the untracked `build.json` untracked;
  - it leaves a separately staged `other.txt` out (exit 0).
- `git add -A -- .dk/specs/004-eng` would have swept the untracked `build.json` into the commit, so it is not used.
- A pathspec of an untracked file makes the commit fail with "did not match any file(s) known to git". So only tracked files outside the folder are named.

**Decision**: `git mv`, then rewrite, then one `git commit -- <old folder> <new folder> <tracked files rewritten outside it>`. It runs through `taskrun.git` (`taskrun.py:61-73`, `proc.run`), because commit hooks run.

**Alternatives considered**: `os.rename` plus `git add -A` (sweeps untracked files into the commit); leaving the move staged for the person (the next `task begin` snapshots the whole renamed folder as pre-existing dirt, and `task verify` then commits only the ticked `tasks.md` out of it, `taskrun.py:509-514`, `:856-861`).

## R3 — Which references are structural, and what "quoted" means

**Question**: the issue's structural list is the active feature, the artifacts' `**Feature**:` and title lines, dkify's own state, and a path into the folder. Everything else is listed, and nothing in a fixture or a quoted string is rewritten. What rule draws that line mechanically, and does it keep rocksteady's three quoted facts intact?

**Finding**: `templates/` puts the name in the first line of `tasks.md` (`# Tasks: NNN-name`), `context.md` (`# Feature memory: …`) and `stage-status.md` (`# Feature NNN-name — Stage Status`). It also puts it in the `**Feature**:` value of `spec.md`, `plan.md` and `checklist.md`. On the same line, `spec.md` and `checklist.md` carry `**Branch**: \`<branch>\``, and after a rename that branch really is still the old one. No core code parses these lines (I grepped `stage.py`, `tasks.py`, `state.py`, `report.py`, `nudge.py`, `hooks.py`), so they are for people. A path into the folder appears in task rows' declarations (inline backticks, `tasks.md`), in `stage-status.md`'s `**Feature dir**:`, in `analysis.json` locations, and in docs and comments.

**Spike** (a 20-line script over the planted lines below): the rule is a path match `\.dk/specs/<old>(?![a-z0-9-])`. It is quoted when the text before it on its line holds an odd number of `"` or of `'` not between two letters, or, outside Markdown, of backticks. The results:

| Line | Result |
|---|---|
| fixture JSON `"title": "probe: comment RPC (feature 003)"` | no path: listed (and the file is a fixture) |
| quickstart `--title "probe: comment RPC (feature 003)"` | no path: listed |
| changelog ``made the branch `feature/003-engineering-channel-reports` `` | no path (`feature/`, not `.dk/specs/`): listed |
| doc ``See `.dk/specs/003-…/plan.md` for the plan.`` | rewritten (inline backticks in Markdown are a code span) |
| doc `Philipp's note: .dk/specs/003-…/plan.md` | rewritten (the `'` is an apostrophe) |
| `src/app.py` `# see .dk/specs/003-…/plan.md` | rewritten |
| `src/app.py` `PLAN = ".dk/specs/003-…/plan.md"` | quoted: listed and marked |
| `tests/test_x.py` `path = '.dk/specs/003-…/tasks.md'` | quoted: listed and marked |

A Markdown fenced block (lines between ```` ``` ```` or `~~~` fences) also counts as quoted. A quickstart's commands and an evidence file's captured output are records of what was run, so a person decides. The fence state is the count of fence lines above the match, from the file read once.

**Decision**: FR-003 and FR-004 as specified. In dkify's own JSON inside the moved folder, a string value equal to the old name or starting with `.dk/specs/<old>/` is structural (FR-003(b)), because those files are dkify's records of the feature (`memory/auto.json`, `memory/build.json`, `analysis.json`). The quote rule would otherwise leave every one of them.

**Alternatives considered**:
- replace everywhere except fixtures (rocksteady's quickstart and changelog would still have been rewritten if they had held the full name in prose);
- a per-language parser for strings and comments (core lines out of all proportion, and still wrong for Markdown);
- rewriting only inside the folder (leaves dangling paths in docs and other specs, which the issue names as structural).

## R4 — Fixtures and groups, by path

**Question**: how are fixtures recognised, and how are matches grouped into the issue's code comments, tests, fixtures and docs?

**Finding**: rocksteady's fixture is `tests/fixtures/eng-reports/…`. dkify's own are `tests/fixtures/…`. The common conventions are `fixtures/`, `fixture/`, `testdata/` (Go), `__fixtures__/` and `__snapshots__/` (Jest), `golden/`, and `.snap` files. Test files are under `tests/`, `test/` or `__tests__/`, or are named `test_*`, `*_test.*`, `*.test.*` or `*.spec.*`. Docs are `.md`, `.rst`, `.txt` and `.adoc`, or anything under `docs/`.

**Decision**: the first matching group by path wins, in the order fixtures, tests, docs, else `code`. The issue's "code comments" group is `code`, because a match in a code file can be a comment or a string, and the `quoted` mark tells them apart for paths. There is no config key: a fixture in an unusual place is still never rewritten unless it holds an unquoted path into the folder, and every match in it is listed.

## R5 — Carrying the records: rewrite in place, or an alias table

**Question**: should the records be rewritten, or should readers map old names to new?

**Finding**: an alias would have to be applied by every reader in R1. `runlog.attempts` is one, but `report.py` (`:241`, `:275`, `:296`, `:307`) and `nudge.py:92` read `tasks.jsonl` directly. `gates.merged_head` reads `full-gates.jsonl` itself, and `swarm.manifests` has four consumers. That is ten call sites to change and test, against one writer in the rename.

The attempt schema is add-only (`runlog.py:4-6`, `tests/unit/test_runlog.py:11-12`). A changed value of `feature` is not a renamed field. Adding `renamed_from` keeps the history inside the record itself.

A line appended while the file is being rewritten would be lost by `os.replace`. Three things guard against it:
- the rename refuses while any task is open in the checkout (`task begin` already allows only one per working tree, `taskrun.py:485-488`);
- it refuses while a swarm run of the feature is prepared;
- it re-reads the file and redoes the rewrite when the size changed between its read and its replace.

**Decision**: rewrite in place. Each line of the feature is re-serialised as `record_attempt` writes it (`json.dumps(…, default=str, ensure_ascii=False)`), with `feature` set to the new name and `renamed_from` kept from an earlier rename, else set to the old name. Every other line is kept byte for byte. Manifests are rewritten with `swarm.save_manifest` (`swarm.py:144-145`, atomic). This is D-2026-10-20-rename-carries-records.

**Alternatives considered**: an alias table (`.dk/runs/renames.jsonl`) read by every reader (ten call sites, and any reader added later must remember it); appending copies of the old lines under the new name (doubles attempts in `report review`, and miscounts first-pass rate).

**Risk**: an outside reader that tails `tasks.jsonl` by byte offset sees a shorter or longer file after a rename. The line count is unchanged. I found no such reader in dkify or dk-os; dkify-ops syncs lines (`runlog.py:29`).

## R6 — Names, numbers and the next free one

**Question**: how are `<old>` and `<new>` resolved, and when is a number taken?

**Finding**:
- `features.resolve(project, name)` (`features.py:72-90`) takes a full name, number or slug and fails on none or several. That is exactly the rocksteady case after the merge: both `003-…` folders exist, and `003` alone is ambiguous.
- `features.create` picks `max(local folders + taken_numbers) + 1` (`features.py:134-135`).
- `taken_numbers` (`features.py:100-133`) counts branch names, specs at every branch tip, live origin branches and other worktrees' folders. It includes the old feature's own number, through its folder and its branch, so the number check applies only when the number changes.

**Decision**:
- `<new>` may be a full name, or digits that keep the old slug.
- When omitted, the number is `create`'s next free one.
- A changed number that `taken_numbers` holds is refused, and the refusal names the next free one.

## R7 — Other checkouts, and an interrupted rename

**Question**: `.dk/runs/` is per checkout (gitignored). How do a second checkout's records follow, and what does a re-run do?

**Decision**: when `.dk/specs/<old>/` is absent and `.dk/specs/<new>/` exists, the command carries over this checkout's records only, commits nothing, and says the folder was already moved (FR-009). The same path completes a rename interrupted after its commit.

The dirty-tree refusal applies on both paths. A rename interrupted between the move and the commit leaves the staged move, so a re-run refuses until the person commits or restores it; another checkout that took the commit is clean and passes. The move is undone automatically only when the commit itself fails (R8).

A folder that holds no tracked file (a feature created and not yet committed) cannot be moved with `git mv`, which says "not under version control". It is renamed with `os.rename`, and the commit's pathspec then leaves both folder paths out, because a pathspec git does not know fails the commit (R2).

## R8 — The commit and its attribution

**Question**: how is the commit made, and what if it fails?

**Finding**: `task verify` builds its author and trailer with `taskrun.attribution(project, cfg)` (`taskrun.py:183-192`) and commits through `taskrun.git` with `-F -` and `--author` (`taskrun.py:862-871`). A failing commit hook raises `gates.GitError` (`taskrun.py:70-72`).

**Decision**:
- The subject is `docs(<new>): rename feature <old> to <new>`, followed by the attribution trailer when there is one. There is no `Run-Id:`, because this is not a task attempt.
- On a `GitError` the original contents are written back and the folder is moved back with `git mv`. The records are untouched, because they are carried only after the commit. The command exits 1 with the git error.

## R9 — Where the code lives, and what it costs

**Question**: can any part live outside `src/dkify`, as 677 put its command in a script?

**Finding**: the records are JSONL and JSON that only Python in dkify writes safely, and the number check is `taken_numbers`. A POSIX script could do the move and the grep, but not the records, and the issue's third Done-when bullet is about the records. Splitting one command between a script and core would need two invocations, or a script calling back into core. The guidance change is one sentence in `dk-specify.md`.

**Estimate** (non-blank lines, from a sketch of the function I wrote outside the repository; about 90 lines for `features.py`):

| Area | Lines |
|---|---|
| `features.py`: `Refused`, the group patterns, `_classify` (one line's verdict) | 22 |
| `features.py`: `rename`: resolve, scan, rewrite, move, commit, roll back | 36 |
| `features.py`: carry the records, the active feature, the already-moved path | 16 |
| `features.py`: refusals | 12 |
| `cli.py`: the parser, the dispatch, the human report, exit 2 for a refusal | 14 |
| **Total** | **about 100** (85 to 115) |

`src/dkify` is 13,489 at 07e8476b against `CORE_LINES = 13500`. This feature takes it to about 13,590, so `test_core_line_budget` fails until #743 raises the budget to 15,000, as Philipp accepted. The imports stay inside `rename`. `features.py` is imported by the plan gate (`hooks.py:482-486`), so its top level gains only the exception class and two compiled patterns.

## R10 — The sibling lanes planned today

**Question**: does the rename have to rewrite anything that 740–743 add?

**Finding**:
- 740 (#709, requirement trace) keys on requirement ids in `spec.md` and tests, not on feature names.
- 741 (#710, grounding notes) cites source paths and commits. A note citing `.dk/specs/<old>/…` outside quotes is a path into the folder, so FR-003(c) rewrites it. Its staleness check then sees the cited path change, which is the truth.
- 742 (#711, product model) records the spec that last changed a node. If it records a bare feature name, a rename leaves it as a match to review. If it records the path `.dk/specs/<name>/`, the rename follows it.
- 743 (#707, remote gates) keys its run directories on run ids.

**Decision**: nothing to add here, because this feature lands first. My note to 742: cite the changing spec by its `.dk/specs/<name>/` path, so a rename follows it.
