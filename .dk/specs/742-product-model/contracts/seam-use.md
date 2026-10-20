# Contract: the seams this feature uses, and the three it changes

742 adds no second staleness rule, no second trace and no second ref reader. It calls the functions below. Each change to another feature's function is made in that function's module, and that feature's contract is updated in the same row (T005).

## 741: `src/dkify/ground.py`

Used unchanged, as 741's `contracts/seam.md` fixes them:
- `ground.cite(line)` (through `facts`);
- `ground.check(project, cites)`: once per `model status`, `show`, `render` or leg, over every source line of every node of the areas read. Two git calls.
- `ground.pin(project, files)`: once per `model render`, over the named areas' files. Two git calls, none when nothing is unpinned.

**Changed: `ground.facts(text)` joins the seam.** 741 keeps it private to its command and does not fix its shape. 742 needs it, so `contracts/seam.md` of 741 gains this section, and the function gains `end`:

```python
facts(text: str) -> list[dict]
# one dict per fact heading, in file order:
{"id": "job-b", "claim": "job-b posts …",
 "line": 21,            # the heading's line, 1-based
 "end": 27,             # new: the fact's last line, before the next level-1 or level-2 heading or at the end
 "cites": [{…cite() dict…, "line": 24}, …],   # its source lines, each with its own line number
 "problems": ["line 25: not \"Sources: `path`, … @ <commit>\"", …]}   # malformed lines, a duplicate id, no source line
```

- Unchanged for 741: `status()` ignores `end`.
- 741 builds `facts` before 742 starts, and its shape is not fixed anywhere. T005 makes it return exactly this shape. Where 741's keys differ, T005 renames them and adapts 741's `status()` in the same row, with 741's tests unchanged and green.
- About two lines (R12).
- The state of a fact is still computed by its caller: 741's `status()` and 742's `nodes()` fold the line states with the same order (`invalid`, `unsourced`, `unknown`, `stale`, `fresh`). A fact with a problem is `invalid`; with no source line it is `unsourced`.

## 740: `check.trace`

Used unchanged, as 740's `contracts/cli.md` (Python seam) fixes it, once per `model status`, `show` or leg:

```python
check.trace(project,
            cfg | {"check": cfg["check"] | {"trace_prefixes": [area.upper() for area in areas]}},
            {f"model/{area}": (text_of_the_area_file, None) for area in areas})
```

- `scope = None`: every file that `check.trace_tests` matches counts.
- `report = None`: every area gets a result.
- `findings` are added to the model's findings verbatim. `docs[*].covered`, `exempt` and `uncovered` give `model show` its invariant lines.
- One git call (`ls-files`).

The trace's own leg (`leg_trace`) never sees the model: it reads `spec.md` files only.

## 676: `features.taken_numbers` becomes `features.spec_trees` plus its caller

**Changed: the ref reading is factored out.** `taken_numbers` (`features.py:100-127`) keeps its signature, its result and its three warnings word for word. The reading moves into:

```python
spec_trees(project: Path) -> dict
{"refs": [(sha, name), …],        # for-each-ref heads then remotes (refname:short), then origin's live heads from ls-remote
 "tree": {sha: tree_id},          # each tip's .dk/specs tree, for tips that have one
 "names": {tree_id: [feature, …]},# the feature folders (FEATURE_DIR) in each distinct tree
 "unfetched": [name, …],          # origin's live branches whose tip this clone does not hold
 "offline": bool,                 # ls-remote failed and the clone has a remote
 "unread": bool}                  # the cat-file batch failed
```

- Git calls: `for-each-ref`, `ls-remote --heads origin` (10 s), `git remote` only when `ls-remote` failed, one `cat-file --batch-check` of every distinct tip and `<tip>:.dk/specs`, one `show` of the distinct trees. The `show` output is split per tree on its `tree <id>` header.
- It prints nothing. Each caller words its own warnings: 676 for feature numbers, 742 for overlaps.
- `taken_numbers` adds its `git_root` guard and its `worktree list`, as today.

## `paths.git` takes bytes

**Changed: one line.** `paths.git(root, *args, input=…)` (`paths.py:86-92`) runs in binary mode when `input` is `bytes` (`text=not isinstance(input, bytes)`) and then returns `bytes`. With a `str` or no input, nothing changes. `model._read` uses it for `cat-file --batch`, whose headers give sizes in bytes.

## What 742 owns

- `model.py`: `areas`, `nodes`, `spec_line`, `finished`, `_read`, `open_specs`, `overlaps`, `trace`, `findings`, `leg`, `render`, `show`, `cmd_model`, `register`.
- `check.LEGS` gains `("model", …)` last, importing `dkify.model` only when the leg runs.
- Nothing on a hook path imports `dkify.model`.
