# Contract: the active-wave record

Path: `<project>/.dk/runs/swarm-active.json` (local state; `.dk/runs/` is ignored by git). Written only by `swarm.py`, read by the plan-gate hook.

```json
{"schema": "dk.swarm-active.v1",
 "runs": {"20261025T111218-dd446f": {"feature": "001-demo", "lead_branch": "001-demo", "base": "<40-hex>",
                                      "tasks_rel": ".dk/specs/001-demo/tasks.md",
                                      "lanes": {"T001": ["a.py", "tests/test_a.py"], "T002": ["b.py"]}}}}
```

- **Written** by `swarm prepare` after `swarm.json` (one entry per prepared run; lanes = each task's declared paths), by `swarm amend` (adds paths). Atomic: temp file plus rename.
- **Removed** (the run's entry) by `swarm merge` once the run leaves `prepared` (merged or unverified), and by `swarm abort`. The file is deleted when no entry is left.
- **Derived**: every entry mirrors a `prepared` `swarm.json`. A reader that finds the run's `swarm.json` missing or not `prepared` treats the entry as gone and may remove it. An unreadable file, or another `schema`, reads as no active wave.
- A run prepared by a dkify without this record has no entry: the guard does not apply to it.
