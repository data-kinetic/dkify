# Contract: how `dkify feature new` finds taken numbers

The command line is unchanged: `dkify [--json] feature new [--no-branch] <short name>`. There are no new flags and no new config keys. What changes is which numbers count as taken, and two warnings.

## Number chosen

`max(taken) + 1`, formatted with at least three digits (`features.py:119`, unchanged), where `taken` is the union of the following.

| # | Source | How it is read | Pattern | Status |
|---|---|---|---|---|
| 1 | This checkout's `.dk/specs/` directories | `all_features(project)` | `FEATURE_DIR` | unchanged (`features.py:118`) |
| 2 | Local and remote-tracking branch names | `git for-each-ref refs/heads refs/remotes` | `FEATURE_REF` | unchanged |
| 3 | origin's live branch names | `git ls-remote --heads origin` (10 s) | `FEATURE_REF` | unchanged |
| 4 | `.dk/specs/` at every local and remote-tracking branch tip, and at every live tip the clone holds | one `git cat-file --batch-check`, then one `git show --no-color <tree>…` | `FEATURE_DIR` | **new**; replaces the single `ls-tree refs/remotes/origin/HEAD:.dk/specs` (`features.py:110`) |
| 5 | `.dk/specs/` directories on disk in this clone's worktrees | `git worktree list --porcelain`, then `all_features(<path>)` | `FEATURE_DIR` | **new** (US3) |

- Tips are de-duplicated by commit and trees by object id before they are read.
- At most 7 git calls are made, whatever the number of refs: `rev-parse` (git root), `for-each-ref`, `ls-remote`, `remote` (only when `ls-remote` failed), `cat-file`, `show` (only when a tip holds `.dk/specs`), and `worktree list`.

## Warnings

All of these go through `emit.warn`: `warning: …` on stderr, or with `--json` a `{"event": "warning", "message": …, …data}` line on stdout. The exit code is unchanged (0 on success), and the feature is created either way.

| When | Message (human) | Data |
|---|---|---|
| `ls-remote` failed and a remote exists | `could not list origin's branches; the feature number was checked against this clone only` | none (**unchanged text**) |
| One or more live tips are not in the clone's objects | `origin has <n> branch(es) this clone has not fetched (<a>, <b>, …): their specs were not checked, so the number may be taken there; fetch to check it (git fetch origin)` | `branches`: the sorted list of branch names |
| `cat-file` failed or timed out | `could not read .dk/specs on this clone's branches; the feature number was checked against branch names only` | none |

- The unfetched warning appears at most once per run and names every unfetched branch. It never appears when `ls-remote` failed, because then nothing is known to be unfetched.
- Tests match on the stable fragments: `has not fetched`, each branch name, `fetch to check it`, and `checked against branch names only`.

## Not in this contract

- No refusal. No automatic `git fetch`.
- Uncommitted specs on another machine are not seen.
- Branch names are matched by `FEATURE_REF`, exactly three digits, unchanged.
