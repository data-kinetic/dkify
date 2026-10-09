# Contract: `run_usage export` — the 3.6 lane's `dk.run.v3` hand-off to dkify-ops

> **Status**: agreed 2026-10-06 between this feature (the producer: dkify projects) and the
> dkify-ops run-sync work (the consumer: dk-os spec 014 S5 transports), confirmed by the
> coordinator. It implements the brief's AD-8 and AD-9: **one projection, dkify-side; one
> transport, dkify-ops**. Nothing in dkify opens a socket to DK-OS.
> **Readers**: dkify-ops `run-sync` (dk-os `python/dkify-ops`), and the replay harness of this
> feature (Stage 4), which calls the same projection.

## 1. The command

```bash
uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage export \
    [--since <YYYY-MM-DD | RFC 3339>] [--feature <name>] [--out <file>]
```

Run in a dkify 3.6 project (it finds the project from the working directory, as every dkify
command does). It reads `.dk/runs/tasks.jsonl` (attempts) and `.dk/runs/events.jsonl`
(`task.usage` records written by `run_usage capture`); it writes nothing under `.dk/`.

## 2. Output

| | |
|---|---|
| Channel | **stdout**, or `--out <file>` (written to a temp file, then renamed over the target: never half-written) |
| Format | **NDJSON**: one `dk.run.v3` document per line, UTF-8, `\n`-terminated, compact JSON with sorted keys |
| One line is | one task attempt × one `task.usage` revision |
| Order | attempt timestamp ascending, then `run_id`, then `revision` |
| stdout purity | stdout carries **only** record lines. Every human line, warning and the closing summary go to **stderr** |
| Validation | every line is validated against the vendored `schemas/dk.run.v3.json` before it is printed. An attempt whose document would not validate is **not printed**; its `run_id` and the failing JSON pointer go to stderr |

dkify-ops accepts the same NDJSON as a file, a directory of `*.ndjson` read in name order, or
stdin (`-`). It validates every line again; one invalid line means it queues nothing and exits 1
with the line number and JSON pointer. Export never prints a line that could trip that.

**Producer version** (dkify-ops T067): `dk.run.v3` carries no dkify version, so `dkify ops run-sync` stamps the version of the dkify it dispatches with. When the records come from a dkify that is not the installed one (this branch's checkout or a worktree venv), pass `--producer-version <semver>` to `run-sync`, set to the version of the dkify that ran `run_usage export`: `uv run --project <dkify checkout> python -c 'import dkify; print(dkify.__version__)'` (pyproject's version; `3.7.2` on this branch since its port to 3.7.2).

## 3. Exit codes (dkify's convention)

| Exit | Meaning |
|---|---|
| 0 | every attempt in scope was exported |
| 1 | at least one attempt was **not** exported: it failed validation, or its cohort is unknown (`cohort-unknown`: the session's main transcript can no longer be read, so whether Context Mode was loaded cannot be proved). The valid records are still printed; the missing ones are named on stderr. An unknown cohort is never exported as `extensions: []` |
| 2 | usage or precondition: not inside a dkify project, an unreadable schema, a bad flag |

## 4. Revision and idempotency

- `revision` = the `task.usage` record's `revision`: **1** at the first capture of an attempt.
- `run_usage capture --recompute` appends a new `task.usage` with `revision` + 1; the next
  export prints the **new revision as a new line** (and the earlier revisions too, unchanged).
- Export is deterministic: the same attempt line and the same `task.usage` revision always
  produce the same bytes. Re-running export reprints the same lines.
- **dkify-ops is idempotent on (`run_id`, `revision`)**. The same revision with different
  content gets 409 `run_revision_conflict` from DK-OS, which dkify-ops reports and never
  retries. Export itself keeps no "already sent" state.
- An attempt with no `task.usage` yet is **not exported** (capture has not run for it); export's
  stderr summary counts these, and `capture` reports them too (SC-001 wants that count at 0).
  An attempt captured as `unmeasured` **is** exported, with all five `tokens` `null` and
  `compactions: null`.

## 5. Ids the transport fills

| Field | Export writes | Who fills it |
|---|---|---|
| `workspace_id` | `null`, always | dkify-ops, from the `dkify connect` binding |
| `repository_id` | `null`, always | dkify-ops, from the binding |
| `remote_hash`, `source_revision`, `parent_run_id`, `result_channel` | `null` | transport / DK-OS, or not used by this lane |
| `agent_session_id` | the attempt's session id, or `null` outside Claude Code | export |
| `agent_profile` | `null`, always (dkify adapters; DK-OS 012's dk-os lane filters on `null`) | export |

dkify-ops refuses a record whose `workspace_id` is non-null and differs from its binding: the
replay safety net.

## 6. How replay runs are marked

`dk.run.v3` is `additionalProperties: false` and has no field for "replay", so a replay record is
marked by **where it is written and which binding sends it**, never by a field:

- **Live lane**: export run in the dk-os checkout the operator works in. That checkout is bound
  (`dkify connect`) to the live lane's workspace (012 `lanes.json`: `dkos-headless`, to be renamed
  by 012's 3.6 amendment, X-C).
- **Replay lane**: the harness writes its records only to `<out>/records.ndjson` (its `--out`
  directory, beside `matrix.json`), never into the live checkout's `.dk/runs/`. The replay's
  worktrees are deleted after each run, so their attempts reach no other file.
- Replay records reach DK-OS only through a `run-sync` invocation that names the replay
  workspace: the harness's `--expect-workspace <uuid>` / `--expect-api-base <url>` map onto
  dkify-ops' `--require-workspace` / `--require-api-base` (on both `ops status` and `run-sync`).
  The harness refuses to start when connected unless `dkify --json ops status` reports a
  `workspace_id` and `api_base` equal to those values (fail-closed; until dkify-ops reports the
  two fields, a connected replay root cannot start).

## 7. Version gate (dkify-ops' side, recorded for completeness)

dkify-ops sends only when DK-OS `GET /v1/capabilities` lists `dk.run.sync.v3`; until then it exits
2 and queues nothing. Export does not negotiate anything.

## 8. The schema both sides validate against

- `schemas/dk.run.v3.json` on dkify `main`, landed by #617 (R0 on main, 2026-10-07), byte for byte
  the 017 branch's file at `058858bb`: sha256
  `27421396688d0a532d1b7a00ed3d7cc8f0b9b22e7624846a8b673dfa8383467d`. dkify-ops vendors the same
  bytes, so the two copies match and neither side re-pins.
- X-A (017's contract PR merging to `release/3.0`) will not happen: 3.x is frozen (2026-10-05) and
  Philipp put R0 on `main` instead (2026-10-06, #617; decision D012). `tests/unit/test_run_v3_contract.py`
  pins the file on `main`, so a changed byte fails CI where the file lives; no second copy and no
  merge-commit comparison exist. The golden vectors are `tests/fixtures/dk-run-v3/v1.json` (#617), and
  `tests/unit/test_run_usage_export.py` proves the export against them (T031).

## 9. Acceptance (the brief's X-B, line 923 of the amended brief)

A `dk.run.v3` exported from a real 3.6 attempt is returned by `GET /v1/run-records` with its
tokens: the **stored record** is verified, not only the receipt (L033).

## 10. The mapping (summary; the brief's mapping table is the full rule)

`schema` `"dk.run.v3"` · `run_id`, `feature`, `attempt` as recorded; `task` → `task_id` ·
`command` `"dk-swarm"` when the attempt has `swarm_run`, else `"dk-implement"` · `kind` `"task"` ·
`outcome`: `done`→`done`, `gate_failed`→`gate_failed`, `blocked`→`blocked`, `timeout`→`timeout`,
`env_failed`→`blocked`, `abandoned`→`cancelled`, `awaiting_merge`→`done`; `merged` lines are not
attempts and produce nothing · `dry_run` `false` · `revision` from `task.usage` ·
`files_touched_count` `len(files)` · `gates[]` `{name, command, exit_code, elapsed_ms, passed}`
(`exit: null` → `exit_code: 2`, `passed: false`) · `agent`, `agent_session_id` as recorded ·
`model_id` from `task.usage` (`null` when unmeasured) · `model_alias` the attempt's `model`, else
`null` · `commit_sha` the attempt's `commit` · `ended_at` = the attempt `ts`, `started_at` =
`ts − duration_ms`, both rewritten to RFC 3339 · `tokens` all five keys · `compactions` list or
`null` · `extensions` list (`[]` = none loaded) · `cost_*`, `turns` `null`.
