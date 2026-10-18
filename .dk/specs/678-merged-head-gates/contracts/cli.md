# CLI contract: 678-merged-head-gates

The exact strings are the contract that tests assert. `<default>` is `tags.default_branch()`, for example `origin/main`. `<fork>` is the current base, `merge-base HEAD <default>`. `<fork12>` and `<head12>` are the first 12 hex digits.

## The NOT VERIFIED line: `gates.merged_head(project, feature) -> str | None`

- When the base moved and no run covers it:
  `NOT VERIFIED: HEAD took in <default> at <fork12> (a merge or a rebase) after the last run of every gate; run them on the committed head: \`dkify gates run\` on a clean tree`
- When the newest decisive covering run is red, from `gates run` or `feature update`:
  `NOT VERIFIED: gate <failed> failed on <head12> (<reason>); fix it, commit, then \`dkify gates run\``
- Otherwise `None`.

## `dkify tasks`

- Human: after the summary line and any #666 swarm lines, the NOT VERIFIED line on its own line.
- JSON: the result gains `"merged_head": "<line>" | null`. The change is additive. `"unverified"`, the #666 swarm runs, is unchanged.
- The exit stays 0, as with #666.

## `dkify stage close`

- When `merged_head` is set, the command refuses with an `error` event: `Stage <n> cannot close: <line>`. The exit is 2. This check comes after #666's swarm check and before any other.

## `dkify gates run [--only G,…] [--base REF]`

- `--base` now defaults to none, which means HEAD for changed-only gates, as before. The help text is unchanged in meaning.
- A run is recorded for HEAD only when:
  - there is no `--only`;
  - there is no `--base`;
  - the tree is clean outside dkify's pipeline paths (`taskrun.is_pipeline`: `.dk/runs/`, `.dk/specs/`, `.dk/memory/`, `.dk/plans/` and the rest): no tracked change against HEAD and no untracked, non-ignored file except there, so an uncommitted `/dk-build` checkpoint does not stop the record.
- When recorded, changed-only gates check `working_changes(project, <fork>)`, where `<fork>` is `merge-base HEAD <default>` (HEAD when there is no default branch), instead of an empty diff.
- The JSON result gains `"recorded": true | false`, and `"head": "<sha>"` when recorded.
- Human suffix, when recorded: `; recorded as the full-gates run on <head12>`.
- Human suffix, when not recorded: `; not recorded as HEAD's full run (<--only | --base | uncommitted or untracked changes>)`.
- With no gates configured on a clean tree, the command records a pass with no gates and still exits 3: the clean check and the record come before the early return at `gates.py:599-601`.
- The exit codes are unchanged: 0 pass, 1 not green, 2 usage, 3 no gates, 128+n on a signal.

## `dkify swarm merge`

- Unchanged on the outside. Its full-gates run, when it ran, is also appended to `full-gates.jsonl` with source `swarm merge`.

## `dkify dashboard`

- `data.json` gains `"merged_head": "<line>" | null`. The Pipeline panel shows it as `<strong>NOT VERIFIED</strong>` with the rest of the line escaped.

## `dkify report log [--md]`

- `dk.log.v1` gains `"merged_head": "<line>" | null` (additive).
- Markdown, when set, adds this after the summary sentence:
  `**NOT VERIFIED**: <line without its "NOT VERIFIED: " prefix>`

## `dkify feature update [--no-fetch]` — HELD (T013–T016, operator-sign-off: core line budget)

Brings the checked-out feature branch up to date with the default branch, then runs every configured gate on the merged head.

| Step | Behaviour | Exit on failure |
|---|---|---|
| Refuse | no feature branch checked out; uncommitted or untracked changes; an open task (`taskrun.open_tasks`); a swarm run of the feature `prepared` or `unverified`; no default branch | 2, nothing changed |
| Fetch | `git fetch origin <branch of the default>`, unless `--no-fetch`. On failure: warn `could not fetch <default>; merging the local copy` and go on | — |
| Up to date | the default branch is already an ancestor of HEAD and `merged_head` is None: `<feature> is up to date with <default> and verified`, and no gate runs | 0 |
| Merge | `git merge --no-edit <default>` through `proc.run` (git hooks run) | — |
| Conflict | `git merge --abort`, then print each conflicted path and the line `resolve it by hand: git merge <default>, fix, commit, then dkify gates run`. Never resolved automatically | 1, and no gate runs |
| Gates | every configured gate on the merged head, recorded with source `feature update`, using `gates run`'s code | 0 pass, 1 naming the gate, 128+n on a signal |

Run it in the foreground with the shell-tool timeout set to `verify_timeout_ms` from `dkify --json gates list` plus 60000 ms for the fetch and merge, capped at 600000.
