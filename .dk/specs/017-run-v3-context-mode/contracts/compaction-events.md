# Schema Contract: compaction hook events and the per-run Claude settings file

> Internal, per-run, never on a wire. Written by dkify's recorder hook; read by
> `dkify.runtime.compaction.read_compactions`.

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
shlex.quote(str(events_path))`. With Context Mode on, the file also carries the rewritten
Context Mode hooks (see `context-mode-runtime.md`); the recorders are merged in, never replaced.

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

## Reader (`read_compactions(events_path, transcript_path, started_at) -> (list | None, dict)`)

| Inputs available | `compactions` | `result.compaction.source` | `rereads_after` |
|---|---|---|---|
| readable transcript | one entry per `compact_boundary` at/after `started_at` | `transcript` | integer |
| events only | one entry per `SessionStart(source=compact)`, trigger from the preceding `PreCompact`, tokens `null` | `hooks` | `null` |
| neither | `null`, plus transcript event `compaction_capture_unavailable` | — (`result.compaction` absent) | — |

`attempts` = number of valid `PreCompact` lines; `completed` = `len(compactions)`.
A malformed line (bad JSON, unknown trigger, non-int, naive timestamp) is dropped with a
`compaction_event_dropped` transcript note carrying the line number only. The reader never raises
into the run close.

## Tags

`[ZVAL]` `[LOUD]` `[TYPED]` `[PRIVY]` `[NOLOG]`
