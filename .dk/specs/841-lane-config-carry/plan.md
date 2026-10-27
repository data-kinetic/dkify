# Implementation plan: a swarm lane reads the lead's local settings

**Feature**: `841-lane-config-carry`   **Spec**: `spec.md`   **Date**: 2026-10-27

## Summary

A lane worktree is created from HEAD, so it lacks the gitignored `.dk/config.local.toml`, the `local` layer of `config.load` (`config.py` `layer_files`). `prepare` meanwhile computes `verify_ms` from the lead's merged config (`swarm.py`, the `gates.lane_gates` / `verify_timeout_ms` block of `prepare`). Fix: copy the file into each lane right after `git worktree add`, and record it. About +12 to +16 core lines, inside `swarm.py` only.

## The budget question

`src/dkify` has 18,542 non-blank Python lines on main against `CORE_LINES = 20000`. This adds an estimated 12 to 16 (helper about 9, `prepare` about 4, `brief_text` about 3). Open work in the queue adds about 300 more; the total stays under 19,000.

## Technical context

| | |
|---|---|
| Language | Python >= 3.12 stdlib |
| Testing | `tests/acceptance/test_swarm.py` (real throwaway repos; `make_repo`, `Repo.result`, `Repo.work`) |
| Constraints | writes through `_write_text` (temp + `os.replace`); never write through a link; the file stays under `taskrun.LOCAL_ONLY`; no new config key |

## Principles check

- **2 Verify before done**: every test is red on main by assertion. **4 Predictable scaffolding**: atomic write, no link followed on the destination. **5 Consumer contracts**: the prepare result gains `local_config` per lane and the manifest gains `local_config`; fields are added, none renamed. **Enforcement truthful**: that verify never commits the file is proved by a test, not assumed (`taskrun.LOCAL_ONLY` is excluded in `owned()`, and the lane's `.gitignore` carries the path from `dkify sync`).

## Project structure

```
src/dkify/swarm.py                  _carry_local_config (new, beside _write_text); prepare; brief_text
tests/acceptance/test_swarm.py      the lane reads the lead's settings; control; links; unreadable; not committed; after-prepare edit
src/dkify/share/commands/dk-swarm.md  one sentence: lanes read a copy of your local config
CHANGELOG.md, capabilities.toml
```

Functions touched in `swarm.py`: `prepare` (the `m = {...}` manifest literal, the loop body after `git worktree add`, the `out.append`), `brief_text` (one parameter, one bullet), and one new function `_carry_local_config` placed after `_write_text`. Open PR #910 (branch `828-swarm-wave-integrity`) and spec 840 (`mirror`) edit other regions: #910 the merge path, 840 `mirror`/`remove_worktree`. The `prepare` loop lines I touch are the three-line neighbourhood of `git worktree add` and `out.append`; expect a trivial textual merge at most.

## Design

```python
def _carry_local_config(project: Path, wt: Path) -> str:
    """The lead's `.dk/config.local.toml` into a lane (#846, #832): content, never a link, once. `copied|absent|skipped: why`."""
    src = project / ".dk" / "config.local.toml"
    if not src.is_file():  # follows a link; a dangling one is not a file
        return "absent"
    try:
        if (wt / ".dk").is_symlink():
            return "skipped: the lane's .dk is a link"
        _write_text(wt / ".dk" / "config.local.toml", src.read_text(encoding="utf-8"))  # temp + replace: a link at the path is replaced
    except (OSError, UnicodeError) as exc:
        emit.warn(f"{wt.name}: lead's .dk/config.local.toml not carried into the lane: {exc}")
        return f"skipped: {exc}"
    return "copied"
```

`_write_text` creates `.dk/` if HEAD has none and writes `.config.local.toml.tmp` next to the target before `os.replace`, so a tracked link at the target is replaced.

In `prepare`: `m["local_config"] = (project / ".dk" / "config.local.toml").is_file()` in the manifest literal; `carried = _carry_local_config(project, wt)` right after `git worktree add`; `brief_text(..., carried)`; `"local_config": carried` in the `out.append` dict.

In `brief_text`: a bullet after Branch: ``- Local config: `.dk/config.local.toml` copied from the lead at prepare (a snapshot: later edits in the lead's tree do not reach this lane)`` when `copied`; ``- Local config: none (the lead has no `.dk/config.local.toml`)`` when `absent`; ``- Local config: NOT carried (<why>): this lane reads the packaged, machine, server and project settings only`` when skipped.

Why verify never commits it: `taskrun.LOCAL_ONLY` includes `.dk/config.local.toml`; `owned()` returns false for it (it is a pipeline path), and `dkify init`/`sync` write it into `.gitignore` (`scaffold.py`), so `untracked()` does not list it. The test proves both ways: it checks the lane's branch and the lead's history after merge.

`verify_ms` stays computed from the lead's merged config in `prepare`: with the carry, the lane resolves the same local layer, so the figures match (FR-006). The project layer is HEAD's in both (`prepare` refuses uncommitted project markers). No change to that block.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261027-lane-config-whole-file: copy the whole `.dk/config.local.toml`, not only `[gates]` keys | the lane must read the lead's effective config, or `prepare`'s `verify_ms` and the brief disagree with the lane; keys outside `[gates]` also change lane behaviour (`verify.undeclared` picks what `task verify` commits, `tags`, `agents`, `nudge`); a subset needs a TOML parser-plus-writer (stdlib has no writer: +30 lines and a table of "lane keys"); the file is already on this machine in the lead's tree, ignored, and the lane's worktree is removed after merge, so no secret moves anywhere new (dkify config keeps no credentials: API keys come from the environment) | #832's reporter and lesson L-20261022-lane-resource-policy applied only the resource keys by hand (a manual workaround, not a rule); keeps the lane from seeing a lead setting the lead relies on |
| 2 | D-20261027-lane-config-copy-not-link: write content through temp + `os.replace`; never link, never write through a link; an unreadable file or a linked `.dk/` skips with a warning | #847 / spec 840: a symlink followed by a copy writes outside the repo; a link to the lead's file would let a lane edit the lead's settings | a symlink or hard link (a lane could change the lead's file); failing `prepare` (the lane is useful without it, and the warning plus `skipped` is visible) |
| 3 | D-20261027-lane-config-at-prepare-only: copy once, at prepare; no refresh at report or merge | a lane that changes settings mid-run would make its recorded verify timeout and gate grants untrue; a worker's `task verify` must read what its brief said | re-copy at every `task verify` (needs a hook in the lane; moves the file under a running gate) |
| 4 | D-20261027-lane-config-recorded: manifest `local_config` (bool), per-lane `local_config` in the prepare result and a brief bullet | a reader of the run can tell why a lane ran the gates it ran; fields are added, none renamed | a new board event (no consumer) |

## Risks

- A lead's local file with a setting that is wrong in a lane (for example a path relative to the lead's checkout): the lane has the same relative layout under its own worktree, and the worktree is a full checkout; a machine-absolute path works as in the lead. Noted in the brief as a snapshot.
- A project that tracks `.dk/config.local.toml` (force-added) gets the lead's working-tree version in the lane; `taskrun.LOCAL_ONLY` still keeps verify from committing it. Not a supported setup.
- `prepare`'s other callers: `prepare` is the only place a lane worktree is created (`git worktree add` in `swarm.py`); `heal` has its own isolated worktree and is out of scope.
