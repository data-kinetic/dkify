# Contract: `run_usage capture` and the `task.usage` record (`dk.task-usage.v1`)

> Producer: `scripts/run_usage capture` (repo-only tooling; AD-1). Consumers: `run_usage export`,
> `run_usage show`, the replay harness, and any reader of `.dk/runs/events.jsonl` (which ignore an
> event kind they do not know, A-10). Pinned by `tests/fixtures/task-usage.v1.json`: fields are
> added, never renamed.

## CLI

```bash
uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage capture \
    [--since <YYYY-MM-DD | RFC 3339>] [--feature <name>] [--session <id>] [--recompute] [--json]
uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage show [--run <run_id>] [--json]
```

- Scope: every attempt line (`report.attempt_lines` over `runlog.attempts`) in the project,
  narrowed by `--since` (attempt `ts`), `--feature` and `--session`.
- For each attempt in scope with no `task.usage` for its `run_id`: measure and append revision 1.
  With `--recompute`: append `max(revision) + 1` for every attempt in scope.
- Output: one human line per record written (or NDJSON with `--json`, through `dkify.emit`), then
  one closing line: `measured <n>, unmeasured <n> (<reason>: <n>, …), without usage <n>`. The last
  number is SC-001's and must be 0 after a full capture.
- Exit: 0 ok (unmeasured attempts are not failures: they are recorded); 1 when a requested
  `--session` or `--run` has no attempt, or a `context_mode` request was not loaded (warning named
  per session); 2 usage or not inside a dkify project.

## The record

```json
{"ts": "2026-10-06T05:12:44+0000", "event": "task.usage", "schema": "dk.task-usage.v1", "revision": 1,
 "message": "T052 usage: 5.76M input (92 uncached), 38k output, 1 compaction",
 "run_id": "20261006T050044-5ebba2", "feature": "014-dkify-ops", "task": "T052", "attempt": 1,
 "agent": "claude", "agent_session_id": "<uuid>", "context": "subagent", "claude_version": "2.1.291",
 "window": {"started_at": "2026-10-06T05:00:44+00:00", "ended_at": "2026-10-06T05:12:41+00:00"},
 "model_id": "<model id>", "models": ["<model id>"], "messages": 46,
 "tokens": {"prompt": 92, "completion": 38173, "thinking": 23, "cache_read": 5555400, "cache_write": 200048},
 "usage_source": "transcript", "usage_basis": "api-messages; compaction calls not included",
 "compactions": [{"at": "2026-10-06T05:08:02+00:00", "trigger": "auto", "tokens_before": 968296,
                  "tokens_after": 21036, "rereads_after": 3}],
 "extensions": [{"name": "context-mode", "version": "1.0.169", "patch_sha": null}],
 "context_mode": {"requested": true, "loaded": true},
 "unmeasured": null}
```

## Rules (each is a test)

1. **Locate** (R-01): files of session `<sid>` only (`[A-Za-z0-9_-]+`, else `transcript-missing`);
   the file holding the latest `task (verify|abandon) <T>` shell call inside the window. No sid →
   `no-session-id`; no file → `transcript-missing`; no call → `verify-call-not-found`; no usage line
   in the window → `window-empty`.
2. **Window**: `[ts − duration_ms, ts]`, timestamps compared as instants (the attempt's
   `+0000` form and the transcript's `Z` form).
3. **One usage per `message.id`**, the last line for it (R-02).
4. **Scope is the file** (R-03): a subagent file counts every line; a main file skips
   `isSidechain` lines.
5. **Disjoint buckets**: `prompt` = Σ `input_tokens`; `cache_read` = Σ `cache_read_input_tokens`;
   `cache_write` = Σ `cache_creation_input_tokens`; per message, `completion = output − thinking`
   and `thinking = output_tokens_details.thinking_tokens` only when both are ints with
   `0 ≤ thinking ≤ output`, else `completion` = output and that message's `thinking` is unknown.
   A bucket is an int only when every counted message carries it as an int ≥ 0 (`bool` is not);
   otherwise `null`.
6. **Compactions** (R-04): validated `compact_boundary` lines in the window → entries; `[]` when
   readable with none; `null` with every token `null` when unmeasured.
7. **`rereads_after`**: `len(files_read(before B) & files_read(after B))` inside the window, per
   boundary; dkify#537's rules; a count, never a path.
8. **Cohort** (P-9), from the session's **main** file: a `deferred_tools_delta` attachment whose
   `addedNames` include the `mcp__plugin_context-mode_context-mode__` prefix, with the server not in
   `failedMcpServers` → loaded. Loaded + `<project>/.dk/runs/context-mode/<sid>/request.json` →
   `extensions: [{name: "context-mode", version: <request version>, patch_sha: <request
   patch_sha>}]`; loaded without a request → version `"unknown"`. Not loaded → `[]`; and when a
   request exists → `context_mode: {requested: true, loaded: false}` plus a warning naming the
   session. No sid → `[]`. Main file unreadable → `extensions: null` (cohort unknown: export
   withholds the attempt).
9. **Idempotent**: one record per `run_id` unless `--recompute`.
10. **Privacy**: no path, command, message text, tool input or tool output in the record. Tool
    names and paths stay inside the functions that count re-reads.
11. **One writer**: the record is appended by `dkify.emit.event` only (a test greps `scripts/` for any
    other write to `events.jsonl` or `tasks.jsonl`).
