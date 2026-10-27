# Implementation plan: swarm mirror keeps links as links and never writes through one

**Feature**: `840-swarm-mirror-links`   **Spec**: `spec.md`   **Date**: 2026-10-27

## Summary

Replace `shutil.copytree(..., copy_function=_copy_quiet)` in `swarm.mirror` with a small walker that copies a link
as a link, lands every entry through a temporary name and `os.replace` (which replaces the lead's directory entry,
never what a link there points at), unlinks a lead-side directory link before descending, and runs only on run-id
directories. `_copy_quiet` goes. About +8 core lines.

## The budget question

None: +8 against the 20,000 cap (main 18,542).

## Technical context

| | |
|---|---|
| Language | Python ≥ 3.12 stdlib (`os.readlink`, `os.symlink`, `os.replace`, `shutil.copy2`) |
| Testing | `tests/unit/test_swarm_units.py` (it already calls `swarm.mirror` on a lead and a lane under `tmp_path`) |
| Constraints | the lead's two log files and their offsets unchanged; `.git` skipped; read-only files tolerated |

## Principles check

- **4 Verify before done**: each behaviour test fails on main; the write-through test compares the outside file byte for byte.
- **5 Code standards**: one walker, no option, no configuration.

## Reproduction on main (aac4d8c5, 27 Oct)

A lane `.dk/runs/<run>/T001/` with `env/bin/python -> python3.14`, a dangling link and `logs/a.log`; a lane
`.dk/runs/scratch-fixture/`; a lead with `env/bin/python3.14 -> <outside>/python3.14` and `logs -> <outside dir>`.
After `swarm.mirror`: `python` is a regular file, the dangling link is gone, `<outside>/python3.14` holds the lane's
bytes, `<outside dir>/a.log` exists, and `scratch-fixture/` was copied.

## Project structure

```
src/dkify/runlog.py                  RUN_ID, next to new_run_id
src/dkify/swarm.py                   mirror(), _mirror_tree() (replaces _copy_quiet)
tests/unit/test_swarm_units.py       the behaviours; existing test's directory renamed to a run id
tests/unit/test_worktree_connection.py  existing test's directory renamed to a run id
CHANGELOG.md, capabilities.toml
```

## Design

```python
# runlog.py
RUN_ID = re.compile(r"\d{8}T\d{6}-[0-9a-f]{6}")  # new_run_id's form

# swarm.py
def _mirror_tree(src: Path, dst: Path) -> None:
    """Copy `src` into `dst` (#847): a link stays a link, dangling or not, and nothing is written through a link
    the lead already has: each entry lands beside it and `os.replace` swaps the entry, never its target."""
    if dst.is_symlink():  # a link where a directory goes: drop the link, never write into what it points at
        dst.unlink()
    dst.mkdir(parents=True, exist_ok=True)
    for entry in os.scandir(src):
        if entry.name == ".git":  # a nested repository is its own
            continue
        target, tmp = dst / entry.name, dst / f".{entry.name}.mirror"
        try:
            if entry.is_dir(follow_symlinks=False):
                _mirror_tree(Path(entry.path), target)
                continue
            tmp.unlink(missing_ok=True)
            os.symlink(os.readlink(entry.path), tmp) if entry.is_symlink() else shutil.copy2(entry.path, tmp)
            os.replace(tmp, target)
        except OSError:  # a read-only directory from an earlier mirror, or a lead directory where the lane has a file
            continue
```

and in `mirror`, the loop becomes:

```python
    for child in src.iterdir():  # run ids only (#847): attempts and gate logs, never ops/, current, watch/ or scratch
        if runlog.RUN_ID.fullmatch(child.name) and child.is_dir() and not child.is_symlink():
            _mirror_tree(child, dst / child.name)
```

A read-only file is replaced by rename, which needs write permission on the directory only, so the second mirror of
a 0444 file succeeds where `copy2` onto it raised (the reason `_copy_quiet` existed).

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| 1 | D-20261027-mirror-links-as-links: mirror copies links as links and replaces a lead-side entry instead of writing through it | a lane must never change a file outside the lead's tree; a link's identity is part of the record (#847) | `copytree(symlinks=True)` alone (still writes through a lead-side file link via `copy2`, and into a lead-side directory link via `makedirs`); skip-with-warning (loses the newer record) |
| 2 | D-20261027-mirror-run-ids-only: mirror copies only run-id directories | the lead reads attempts and gate logs, which live there; a worker's scratch and a lane's `watch/` are not the lead's (copying `watch/` overwrote the lead's same-named logs) | an ignore list (misses the next scratch name) |

## Risks

- A lane link with an absolute target inside the lane's worktree dangles once the worktree is removed. That is the
  link's real identity, and the lead's readers only read run records; recorded, not changed.
- A test or tool that wrote non-run-id directories under a lane's `.dk/runs/` and expected them in the lead: only
  the two existing tests do, with arbitrary names; they are renamed.
