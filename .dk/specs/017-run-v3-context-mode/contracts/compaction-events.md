# Schema Contract: compaction hook events and the per-run Claude settings file

> Internal, per-run, never on a wire. Written by dkify's recorder hook; read by
> `dkify.runtime.compaction.read_compactions`.
> `rereads_after` is not read from these files: it comes from DKOSPLAT-87's tool-call reader
> (`count_rereads`, below).

## Purpose

How a headless Claude run reports its compaction attempts to dkify, independent of the target
repo's scaffold state and of Context Mode.

## Storage

- **Backend**: files under the gitignored run dir `.dk/runs/<run_id>/`.
- **Files**:
  - `claude-settings.json` — passed as `--settings`, written through `ArgvSpec.prewrite`.
  - `compaction-events.jsonl` — appended by the hook, one JSON object per line (`O_APPEND`).
- **Lifecycle**: written during the run, read once at close, kept with the run dir.

## `claude-settings.json` (Context Mode off)

```json
{
  "hooks": {
    "PreCompact":   [{"matcher": "",        "hooks": [{"type": "command", "command": "<RECORDER>"}]}],
    "SessionStart": [{"matcher": "compact", "hooks": [{"type": "command", "command": "<RECORDER>"}]}]
  }
}
```

`<RECORDER>` = `shlex.quote(sys.executable) + " -c " + shlex.quote(HOOK_SCRIPT) + " " +
shlex.quote(str(events_path))`. (With Context Mode on, the file would also carry the rewritten
Context Mode hooks; that is US-4, out of scope since 2026-10-06 and the 3.6 feature's design
input. On 3.0 Context Mode is always off.)

**Never** written into `CLAUDE_SETTINGS` (`agents/claude.py:358`) or any repo settings file —
`scaffold_extras` would push it into every scaffolded project's interactive sessions.

## Event line

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `hook_event_name` | string | yes | `PreCompact` \| `SessionStart` | from the payload |
| `trigger` | string | PreCompact | `auto` \| `manual` | from the payload |
| `source` | string | SessionStart | `compact` (others ignored) | from the payload |
| `session_id` | string | no | | from the payload |
| `transcript_path` | string | no | | from the payload; used only to locate the transcript, never stored on the record |
| `at` | string | yes | ISO-8601, timezone-aware | stamped by the hook |

Dropped at the source: `custom_instructions` and every other payload key.

## Recorder invariants

- Always exits 0; any exception is swallowed.
- Imports nothing from dkify; stdlib only.
- Every command and path is `shlex.quote`d (checkout paths contain spaces).

## Reader (`read_compactions(events_path, transcript_paths, started_at) -> (list | None, dict)`)

The transcript is the hook payload's `transcript_path` when a valid event carries one, else
`transcript_paths`: the caller passes `ClaudeIntegration.session_logs(session_token)`, the
session-id lookup factored out of DKOSPLAT-87's `tool_calls` (`[]` when that raises
`Unmeasured`). The reader parses `system`/`compact_boundary` lines only and never a `tool_use`
block.

| Inputs available | `compactions` | `result.compaction.source` | `rereads_after` |
|---|---|---|---|
| readable transcript | one entry per `compact_boundary` at/after `started_at` | `transcript` | from `count_rereads`: an integer, or `null` when `tool_calls` raises `Unmeasured` |
| events only | one entry per `SessionStart(source=compact)`, trigger from the preceding `PreCompact`, tokens `null` | `hooks` | `null` |
| neither | `null`, plus transcript event `compaction_capture_unavailable` | — (`result.compaction` absent) | — |

`attempts` = number of valid `PreCompact` lines; `completed` = `len(compactions)`.
A malformed line (bad JSON, unknown trigger, non-int, naive timestamp) is dropped with a
`compaction_event_dropped` transcript note carrying the line number only. The reader never raises
into the run close.

## Re-reads (`count_rereads(integration, record, project_root, boundaries) -> list[int | None]`, amendment X-2)

For each boundary time B (the `compact_boundary` line's `timestamp`, the entry's `at`):

```
before = files_read(integration.tool_calls({**record, "ended_at": B}, project_root))
after  = files_read(integration.tool_calls({**record, "started_at": B}, project_root))
rereads_after = len(before & after)
```

- `integration.tool_calls` is DKOSPLAT-87's reader (#531/#537), so its rules apply unchanged: the
  main conversation only, the closed window `[started_at, ended_at]`, each `tool_use` id once.
- `files_read` is the one helper `score_run` also uses (`agents/runtime.py`, data-model §4a). A
  `Read` path and a plain shell read (`cat`, `head`, `tail`, `nl`, `sed -n`, and a read filtered
  through `grep`/`cut`) count. `Grep`, `Glob`, `Edit` and unclassified shell commands do not.
  Spans are ignored.
- `Unmeasured` (or `UnsupportedInvocation`) from either call gives `null` for every entry. It
  never gives `0`. Hooks-only entries are `null` without a call.
- The paths stay inside this function. Only the integers are returned.

## Tags

`[ZVAL]` `[LOUD]` `[TYPED]` `[PRIVY]` `[NOLOG]`
