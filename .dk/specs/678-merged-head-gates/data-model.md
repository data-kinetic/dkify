# Data model: 678-merged-head-gates

## Full-gates run: one line of `.dk/runs/full-gates.jsonl`

The file is per checkout and gitignored, because `.dk/runs/` is. Each run is appended as one `emit.append_line(..., sync=True)` write, so concurrent writers never tear a line (`emit.py:81-89`). Readers use `runlog.read_jsonl`, which skips a torn line (`runlog.py:79-91`). Fields may be added and are never renamed.

| Field | Type | Meaning |
|---|---|---|
| `ts` | string `%Y-%m-%dT%H:%M:%S%z` | When the run finished. The format is the one task attempts use (`runlog.py:101`), so the two order together. |
| `head` | 40-hex string | The committed head every gate ran on. |
| `feature` | string or null | `features.active(project)` when the run started. A null-feature line never counts for a feature. |
| `source` | `"gates run"`, `"swarm merge"` or `"feature update"` | Who ran it. |
| `run_id` | string | The gate logs' run id: `.dk/runs/<run_id>/gates/`. |
| `verdict` | `pass`, `fail`, `timeout`, `unavailable` or `interrupted` | `gates.verdict(results)`. Only `pass`, `fail` and `timeout` decide. |
| `failed` | string or null | The first gate that was not green. |
| `reason` | string or null | That gate's reason, for example `pytest: exit 1`. |

Writers:
- `dkify gates run`, when there is no `--only` and no `--base`, and the tree is clean outside dkify's pipeline paths (`taskrun.is_pipeline`);
- `swarm.full_gates()`, once its results exist;
- `dkify feature update`, which is held.

Nothing ever rewrites or deletes a line. `dkify report prune` does not touch the file: it is one short line per full run.

## Full-gates run read from a task attempt

A `dk.task-attempt.v1` line with `outcome == "done"`, a `commit` and no `lane_gates` field is read as `{ts, head: commit, verdict: "pass"}` for its `feature`. No new field is added to the attempt schema.

## Derived, never stored

- **Current base**: `git merge-base HEAD <tags.default_branch()>`.
- **Covering heads**: `{base} ∪ git rev-list --ancestry-path base..HEAD`.
- **State**:
  - `clear` when there is no run for the feature, no default branch, no base, or HEAD is an ancestor of the default branch, or when the newest decisive covering run is a pass or is a red `swarm merge` run (that one is #666's to report);
  - `not-verified (base moved)` when there is no decisive covering run while runs exist;
  - `not-verified (red)` when the newest decisive covering run is a fail or timeout from `gates run` or `feature update`.
- **The NOT VERIFIED line** (`contracts/cli.md` gives the exact strings): `gates.merged_head(project, feature) -> str | None`.

State moves with git operations and runs alone:

```
clear ──merge or rebase of the default branch──▶ not-verified (base moved)
not-verified (base moved) ──full run pass on a covering head──▶ clear
not-verified (base moved) ──full run fail or timeout on a covering head──▶ not-verified (red)
not-verified (red) ──newer full run pass on a covering head──▶ clear
clear ──newer gates-run fail or timeout on a covering head──▶ not-verified (red)
```
