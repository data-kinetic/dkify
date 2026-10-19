# Data model: 739-feature-rename

No new file and no new schema. The rename changes values in records that already exist, and adds one field.

## Records carried over (per checkout, `.dk/runs/`)

| Record | Change | Kept as is |
|---|---|---|
| `tasks.jsonl`: a `dk.task-attempt.v1` line whose `feature` is `<old>` | `feature` becomes `<new>`. `renamed_from` is added, with the old name, unless the line already has one (a second rename keeps the first). The line is re-serialised as `runlog.record_attempt` writes it: `json.dumps(line, default=str, ensure_ascii=False)` | every other line, byte for byte, including torn or non-JSON lines; the line order; `ts`; every other field |
| `full-gates.jsonl`: a line whose `feature` is `<old>` (#708) | the same as `tasks.jsonl` | as above |
| `<run>/swarm.json`: a manifest whose `feature` is `<old>` (`dk.swarm-run.v1`) | `feature` becomes `<new>`, written with `swarm.save_manifest` (temp, then replace) | every other key; manifests of other features |
| `active-feature` | becomes `<new>` when it was `<old>`, or when the current branch is `<old>` | any other recorded feature, and no record at all while on another branch |

`renamed_from` is an added field of `dk.task-attempt.v1`, which is add-only (`runlog.py:4-6`). `tests/fixtures/task-attempt.v1.json` and `tests/unit/test_runlog.py::FROZEN` gain it, so the pin covers it.

**Atomicity**: each file is written to a temp file beside it and replaced with `os.replace`. Before the replace, its size is compared with the size it had when read. If it changed, the rewrite starts again from a fresh read, up to three times, and then the rename fails with exit 1, naming the file.

## History, never rewritten

`events.jsonl`, `nudges.jsonl`, `jev.jsonl`, and `<run_id>/` bundles of finished attempts (`snapshot.json`, `invocation.json`, logs). Each records what happened under the name in use at the time.

## Refused rather than rewritten

- Open task pointers, `current/<T>.json`, for any task. One open task per working tree is already the rule (`taskrun.py:485-488`).
- Swarm manifests with `status: "prepared"` for `<old>`. Their lane worktrees and briefs point at the old folder.

## Files in the moved folder

| File | Rewritten |
|---|---|
| any file: line 1, when it starts with `#` | every occurrence of `<old>` on that line |
| any file: a line starting with `**Feature**:` | only the value right after `**Feature**:` (optionally in backticks); `**Branch**:` on the same line is left |
| `*.json` (not under a fixtures path) | a string value equal to `<old>`, or starting with `.dk/specs/<old>/` |
| any file | a path `.dk/specs/<old>` outside quotes and fences (FR-003(c)) |

## The rename's result

`contracts/cli.md` § JSON result: `feature`, `from`, `moved`, `commit`, `rewritten[]`, `records{}`, `matches{fixtures,tests,docs,code}[]`, `branch`, `commands[]`. A match is `{path, line, text, quoted}`.
