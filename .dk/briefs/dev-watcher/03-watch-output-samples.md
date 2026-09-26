# Real watcher outputs from the 2026-09-25/26 maintenance session

Each block is one `watch.sh <pr>` run: it polled `gh pr checks` until nothing was pending, then printed head, merge state, commits behind main, Bugbot's conclusion, and every Bugbot finding as `[commit] path:line title`. Blocks are verbatim.

## task b0dtmtfjn
```
#450 head=68f4a99 CLEAN
behind=0
bugbot success
---[31151d1] src/dkify/pipeline/swarm.py:301 ### Swarm leaves setup blockers uncommitted
---[31151d1] templates/scaffold-distributor/src/dkd/cli.py:1036 ### Broken config.yaml silently skips setup
---[de52238] templates/scaffold-distributor/src/dkd/cli.py:1108 ### In-place setup leaves checkout dirty

#451 head=089d3f4 CLEAN
behind=0
bugbot success

```

## task bzof13bxg
```
#450 head=b0c3f2c CLEAN
behind=0
bugbot success
---[31151d1] src/dkify/pipeline/swarm.py:301 ### Swarm leaves setup blockers uncommitted
---[31151d1] templates/scaffold-distributor/src/dkd/cli.py:1036 ### Broken config.yaml silently skips setup
---[de52238] templates/scaffold-distributor/src/dkd/cli.py:1108 ### In-place setup leaves checkout dirty
---[6539bcb] templates/scaffold-distributor/src/dkd/worktree_setup.py:124 ### Staged rename breaks in-place restore

```

## task bmciaj5nk
```
#427 head=cb5f635 CLEAN
behind=0
bugbot neutral
---src/dkify/pipeline/implement.py:577
### Later bases hide merged lane commits

**High Severity**

<!-- DESCRIPTION START -->
`merged_commits` runs `rev-list HEAD --not` with every lane `base_sha` at once. A later wave's base is a descendant of earlier lane commits, so `--not` that base drops those SHAs from the set even when they are already in `HEAD`. With more than four unticked worker `done` rows across waves, `latest_task_outcomes` then reports `awaiting_merge` while `recover` still sees them as landed.


```

## task b3m4sazme
```
#427 head=430e76d CLEAN
behind=0
bugbot neutral
---src/dkify/pipeline/implement.py:565
### Ancestry heuristic can crash status

**Medium Severity**

<!-- DESCRIPTION START -->
`merged_commits` parses every `started_at` into a list and then calls `min(times)` outside the parse try/except. Mixed timezone-aware and naive stamps raise `TypeError`, so `latest_task_outcomes` blows up once more than four unticked worker `done` rows need a history check. `status`, `run`, `next`, and the conductor all share that path.

---src/dkify/pipeline/implement.py:568
### Ancestry miss deadlocks merged lanes

**Medium Severity**

<!-- DESCRIPTION START -->
The `rev-list --since` shortcut treats a failed git invocation as “nothing is merged,” while recover’s `_already_merged` still uses exact `is_ancestor`. A merged but unticked worker `done` then reads as `awaiting_merge`, is refused for rerun, and is hidden from recover, so the lane cannot be adopted, discarded, or dispatched.

---src/dkify/pipeline/implement.py:716
### Phase holds omitted from waiting

**Medium Severity**

<!-- DESCRIPTION START -->
`held_back` now drops later-phase rows from `pending_tasks`, but `task_view.waiting` only records declared `[needs:]` blockers among the rows that survive that filter. `status`, `next`, and the run `waiting:` lines therefore stay silent, so a later-phase task withheld behind a `⏸`/`⛔` row looks like the feature has nothing left.


```

## task bdk6qaslk
```
✓ PR branch updated
#450 head=6539bcb CLEAN
behind=0
bugbot neutral
---[31151d1] src/dkify/pipeline/swarm.py:301 ### Swarm leaves setup blockers uncommitted
---[31151d1] templates/scaffold-distributor/src/dkd/cli.py:1036 ### Broken config.yaml silently skips setup
---[de52238] templates/scaffold-distributor/src/dkd/cli.py:1108 ### In-place setup leaves checkout dirty
---[6539bcb] templates/scaffold-distributor/src/dkd/worktree_setup.py:124 ### Staged rename breaks in-place restore

```

## task bxiwngukc
```
#431 head=9913159 CLEAN
behind=0
bugbot neutral
---src/dkify/scaffold/upgrade.py:510
### Force skips hold if vendor fails

**Medium Severity**

<!-- DESCRIPTION START -->
`_old_dkd_stays` treats `--force` as proof the pre-lanes dkd will be replaced, so `migrate_lanes` runs with `hold_distributor=False` and can strip `models:` from `distributor.yaml` before vendoring. `_vendor_guarded` only backs up and unlinks regular files, then calls `vendor_tree` unforced, so a directory or symlink orphan still blocks the refresh and leaves the old dkd reading a file it cannot load.


#436 head=1bf23a4 CLEAN
behind=0
bugbot neutral
---src/dkify/scaffold/artifacts.py:325
### Principles stay stale after mode change

**Medium Severity**

<!-- DESCRIPTION START -->
`principles.md` is seeded, so upgrade never runs `render_principles` on a file that already exists. After `dkify config set attribution` and `dkify upgrade`, section 6 keeps the previous mode while `attribution.md` and the generated context block update, and agents that read the constitution follow the old authorship rule.


```

## task bfwl2okva
```
#450 head=de52238 CLEAN
behind=0
bugbot neutral
---templates/scaffold-distributor/src/dkd/cli.py:1108
### In-place setup leaves checkout dirty

**Medium Severity**

<!-- DESCRIPTION START -->
`_inplace_setup` runs `execution.worktree_setup` in the user's real checkout and, on failure, records the environment error without restoring the tree. Isolation only detects a dirty HEAD, a tracked edit, or a stray untracked file after a successful command; a command that writes and then exits non-zero skips that check entirely. Those leftovers stay in the main worktree, and the next `dkd run` refuses with uncommitted changes — the same class of break `_commit_inplace_blockers` already exists to prevent for `blockers.md`.


```
