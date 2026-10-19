# Trim pass (T017), 2026-10-19

Coordinator note: before the final proof, read every line added to `src/dkify` for duplicated parsing, helpers that existing code already covers and long conditionals.

**Looked at and kept**
- `gates.cmd_run` computes the fork with `merge-base HEAD <default>` as `merged_head` does. A shared helper costs 4 lines for two 1-line uses, so it stays inline.
- The clean-tree check calls `working_changes(project)` and the changed-only gates call it again against the fork: two different diffs, not a duplicate.
- `merged_head` reads task attempts through `runlog.attempts` and full runs through `runlog.read_jsonl`, the existing readers. Nothing is parsed by hand.
- The no-gates branch of `cmd_run` cannot fall through to the gate run: `task_run` would start teardown and worktree setup for nothing.
- `report.py`, `tasks_cli.py`, `stage.py` and `swarm.py` each make one call and add only the line they print.

**Trimmed**: `merged_head`'s docstring (3 lines to 2), and `record_full`'s `failed` and `reason` fields (`bad and bad.name`), 2 non-blank lines in all.

**Added lines in `src/dkify` (non-blank), 7b97aaeb to now: +63** (13,399 to 13,462)

| Area | Lines |
|---|---|
| `gates.py`: `FULL_GATES`, `record_full` | 10 |
| `gates.py`: `merged_head` | 22 |
| `gates.py`: `cmd_run` (clean check, note, fork base, record) and the `--base` default | 17 |
| `gates.py`: `import json` | 1 |
| `report.py`: dashboard data, digest, markdown | 7 |
| `stage.py`: `stage close` refusal | 3 |
| `tasks_cli.py`: `dkify tasks` | 1 |
| `swarm.py`: record the swarm merge's full run | 1 |
| `runlog.py`: layout docstring | 1 |
| **Total** | **63** |
