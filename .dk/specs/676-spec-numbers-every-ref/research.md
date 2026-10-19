# Research: 676-spec-numbers-every-ref

Measured on 2026-10-18 against `origin/main` `f6212585` (v3.8.1). git 2.51.0, macOS. The scratch work lives in the session scratchpad and is not committed. Every command below can be re-run.

## R1 — The defect, reproduced on v3.8.1

**Question**: does v3.8.1 reissue a number held on a branch whose name carries none, and does it pass an unfetched head silently?

**Setup**: a bare `origin.git` whose `main` holds `.dk/specs/001-base` and a minimal `.dk/config.toml`. Clone `b` pushes `topic/x` holding `.dk/specs/007-x`. Clone `a` fetches. `DKIFY_HOME`, `GIT_CONFIG_GLOBAL` and `DKIFY_NO_EVENTS` point into the scratch dir. The binary is the worktree's `.venv/bin/dkify` (`dkify 3.8.1`), run as `dkify --json feature new --no-branch <name>` in `a`.

| Case | State of `a` | v3.8.1 issued | Warning | Right answer |
|---|---|---|---|---|
| 1 | `origin/topic/x` fetched, holds 007-x | `002-mine` | none | 008 |
| 2 | `b` then pushed `topic/y` holding 009-y; `a` did not fetch (`git cat-file -e <sha>` fails) | `002-mine2` | none | a warning naming `topic/y` |
| 3 | `a` has a local, unpushed branch `local/z` holding 011-z | `002-mine3` | none | 012 |

**Finding**: confirmed. `taken_numbers()` (`src/dkify/features.py:100-111`) reads `.dk/specs/` only at `refs/remotes/origin/HEAD` (line 110). `topic/x`, `topic/y` and `local/z` do not match `FEATURE_REF` (line 97). The `ls-remote` result (line 106) is used only for branch names (line 109), never to check which commits the clone holds.

**Prototype** (scratch only, not committed: the function the plan specifies, monkeypatched over `features.taken_numbers`):

- In case 2's state: one warning, `origin has 1 branch(es) this clone has not fetched (topic/y): their specs were not checked, …`, and then `012-mine`. The 011-z local branch counts, and 009-y could not be read.
- After `git fetch`: no warning, still `012-mine`. This is the control.
- With `local/z` deleted: `010-mine`. 009-y is now read from `origin/topic/y`.
- With a sibling worktree on `fix/w` holding an uncommitted `.dk/specs/020-w/`: `021-mine`.

The prototype's function is 26 non-blank lines, against 12 today.

## R2 — Reading `.dk/specs/` on every ref cheaply

**Question**: dkify's own clone has many refs. How do we read every tip's specs without one git process per ref?

**Measured** on dkify's clone (read-only): 60 local branches and 93 remote-tracking refs, 153 in all. `ls-remote` lists 92 live heads. That gives 117 distinct tip commits, 149 tips holding `.dk/specs`, and 24 distinct `.dk/specs` trees.

| Approach | git processes | Time (excl. `ls-remote`) |
|---|---|---|
| `git ls-tree --name-only <ref>:.dk/specs` per ref | 152 | 1,073 ms |
| `cat-file --batch-check` for the tree ids, then `ls-tree` per distinct tree | 26 | 222 ms |
| `cat-file --batch-check`, then **one `git show <tree>…`** for all distinct trees | 3 (for-each-ref, cat-file, show) | **50 ms** |
| `ls-remote --heads origin` (already made today, unchanged) | 1 | 1,377–1,618 ms |

**Decision**: `for-each-ref` → one `git cat-file --batch-check` → one `git show --no-color <tree>…`.

- The `cat-file` input holds two lines per distinct tip: `<sha>` (is the commit here?) and `<sha>:.dk/specs` (its tree id, or `missing`).
- `git show` on tree objects prints `tree <id>`, a blank line, and the entries, with a trailing `/` on each directory. Spec directories are the lines ending in `/`.
- The call count is fixed: 3 here, plus `git worktree list` (R4), plus today's `git_root`, `ls-remote` and offline `git remote`. At most 7, whatever the number of refs.

**Rationale**: it has the fewest processes, it is all text, and it needs one small change to `paths.git`: an `input` argument, because `cat-file` reads its queries from stdin.

**Alternatives considered**:

- **Per-ref `ls-tree`**: 152 processes and about 1 s, and it grows with the number of refs.
- **Per-distinct-tree `ls-tree`**: grows with branch diversity, 24 here.
- **`git cat-file --batch` with raw tree parsing**: 2 processes, but it parses binary tree entries, and the hash width differs between SHA-1 and SHA-256 repositories. That costs more lines than `git show`.
- **`git grep -l '' <revs> -- .dk/specs`**: misses spec directories that hold only empty files, and reads blobs for nothing.

## R3 — Which live heads the clone has not fetched

**Question**: how do we tell which of origin's live heads the clone cannot read?

**Decision**: the same `cat-file --batch-check` call. A tip's own line is `<sha> missing` when the clone does not hold the commit. The live heads whose sha is missing are the unfetched branches. They are named in one warning, sorted, with their names in the JSON data (`branches`).

**Rationale**: it costs no extra process. A stale remote-tracking ref whose remote branch has since advanced shows up correctly: the old tip is read, and the new tip is named as unfetched.

**Alternatives considered**: `git rev-list --no-walk --ignore-missing <shas>` is a second process and argv-bound. Comparing `ls-remote` shas with the remote-tracking refs' shas gives a wrong answer when the commit is held under another ref.

## R4 — Local branches and other worktrees

**Question**: should the specs on local branches, and spec directories in this clone's other worktrees, count too?

**Finding**: on this machine, `675-release-image` exists only as a local branch of dkify's clone, checked out in a sibling worktree. Its name matches `FEATURE_REF`, but a ticket-named local branch would not. Local tips are in the same `cat-file` batch at no extra cost.

An uncommitted spec directory is visible only on disk. The prototype counted it through `git worktree list --porcelain` and `features.all_features(<worktree>)`, which already reads one checkout's `.dk/specs/`. That is one git call. A registered worktree whose directory is gone yields nothing, because `all_features` checks `is_dir()`.

**Decision**: count both. Local branches go with US1. Other worktrees are US3, P3, and can be cut.

**Alternative considered**: remote-tracking refs only. That is the literal reading of #704, and it misses the 675 case on this very machine.

## R5 — Partial clones fetch missing objects on demand

**Question**: in a partial clone, does reading `<sha>:.dk/specs` reach the network?

**Measured**: in a scratch `--filter=tree:0` clone, `cat-file --batch-check <sha>:.dk/specs` fetched the missing tree from the promisor remote. `count-objects` showed in-pack objects going from 3 to 7. With `git --no-lazy-fetch` the same query printed `missing`, exit 0.

**Decision**: do not pass `--no-lazy-fetch`. It exists only in git 2.44 and later. Xcode's Apple Git 2.39 would reject it (exit 129), and every Mac on that git would lose the spec read.

- The exposure is bounded. `paths.git`'s 30 s timeout ends the call, and FR-008's warning then says the specs were not checked.
- Blobless clones (`--filter=blob:none`, the common kind) hold every tree, so they are not affected. Only treeless clones, mostly CI, are.
- Today's code already has the same exposure: its one `ls-tree` on `origin/HEAD`.

**Alternative considered**: setting `GIT_NO_LAZY_FETCH=1` in the child's environment. Older git ignores it. But `paths.git` takes no `env`, and adding one costs a line for a rare clone shape. If treeless clones show up in practice, this is the follow-up.

## R6 — Width of a spec directory's number

**Finding**: `FEATURE_REF` (`features.py:97`) matches exactly three digits. `FEATURE_DIR` (`features.py:12`) matches three or more. `create()` formats with `:03d` (`features.py:119`), so it can issue `1000-…`. After that, v3.8.1's spec read could not see that number on another branch.

**Decision**: parse spec directory names with `FEATURE_DIR` and branch names with `FEATURE_REF`, which is unchanged. Widening `FEATURE_REF` would also count four-digit issue numbers in branch names (`fix/1234-…`). This costs no lines.

## R7 — Red-first rows under a green gate

**Question**: this repo's task gate is the full pytest run with `-x` (`.dk/config.toml` `[[gates.extra]]`). How does a test row land red without failing that gate?

**Decision**: each new test that fails on `f6212585` is marked `@pytest.mark.xfail(strict=True, reason="#704: red until T0nn")`.

- `strict=True` makes an unexpected pass fail the suite, so the row's own green gate proves the test is red on unchanged code.
- The row also records `uv run pytest --runxfail <node ids>`, with the real assertion failures, in `evidence/red-first.md`.
- The code row that turns a test green removes its marker in the same commit.
- Controls (no warning when fetched, the offline warning, a tip without specs) pass before and after, and carry no marker.

**Alternatives considered**: test and code in one row loses the separate red proof. A failing test row is rolled back by `task verify` and can never land. Nothing in the suite uses `xfail` today, so this is a new pattern, recorded in plan Decisions.

## R8 — Observation: issue numbers inflate feature numbers (no change here)

**Finding**: `FEATURE_REF` matches any `/NNN-x` segment. So `fix/523-feature-numbers`, `feat/666-verify-wait` and `fix/673-heredoc-not-a-write` count as feature numbers 523, 666 and 673. That is why dkify's features jumped from `004-context-mode-36` to `674-memory-hygiene`, `675-release-image` and this feature, 676. Nothing collides, but numbers stop being dense.

**Decision**: unchanged. Branch-name matching is what catches a just-created `NNN-…` branch before its spec is committed. This is recorded for Philipp and Nick as a separate decision, not taken here.
