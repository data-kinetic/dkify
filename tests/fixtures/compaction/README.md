# Compaction fixtures (017-run-v3-context-mode, T003)

Static inputs for `dkify.runtime.compaction.read_compactions`: Claude Code transcripts and the
recorder hook's `compaction-events.jsonl`. Contract: `.dk/specs/017-run-v3-context-mode/contracts/compaction-events.md`.
Tags: `[ZVAL]` `[LOUD]` `[TYPED]` `[PRIVY]`.

Every free-text field carries `FILE-CONTENT-NEVER-LEAVES`; a test that finds it on a record,
transcript event or wire has found a leak (FR-013). The run under test spans
`2026-10-05T10:00:00Z`–`10:30:00Z`, session `0b7f6c1e-5d2a-4c3b-9e8f-1a2b3c4d5e6f`.

**No transcript here carries `tool_use` lines.** The compaction reader parses `system` /
`compact_boundary` lines only. Session logs with tool calls (for `rereads_after`) are built
with `tests/claude_log_fixtures.py` — `_claude_log(..., extra=[compact_boundary(...)])` —
never hand-written here, so they stay the shape DKOSPLAT-87's reader is tested against.

## Transcripts

| File | Completed boundaries at/after 10:00 | Notes |
|---|---|---|
| `transcript-no-boundary.jsonl` | 0 | a `system` line of another subtype, which is not a boundary |
| `transcript-one-boundary.jsonl` | 1 | 10:10 `manual`, 151234 → 18765 |
| `transcript-two-boundaries.jsonl` | 2 | 10:10 `auto` 160012 → 20480; 10:20 `manual` 98000 → 15000 |
| `transcript-pre-run-boundary.jsonl` | 1 | 09:50 `auto` is before the run (a `--resume`d session) and is excluded; 10:10 `manual` counts |
| `transcript-bad-values.jsonl` | 2 | 10:10 `preTokens: true` (bool is not an int), `postTokens: -1` → both `null`; 10:11 `"151234"` and `18765.5` → both `null`; 10:12 trigger `sideways` → line dropped; 10:13 naive timestamp → line dropped |
| `transcript-unreadable.jsonl` | — | a truncated line, then bytes that are not UTF-8; must not raise into the run close |

## Hook events

`hook-events.jsonl` — all valid. Two `PreCompact` (10:09:58 `auto`, 10:19:58 `manual`), two
`SessionStart` `source: compact` (10:10:01, 10:20:01), one `SessionStart` `source: startup`
(ignored). Hooks-only reading: `attempts == 2`, two compactions with triggers `auto` then
`manual`, tokens and `rereads_after` `null`. `transcript_path` contains spaces
(`/Users/dev/My Projects/work tree/…`), and does not exist.

`hook-events-malformed.jsonl` — one note per dropped line, carrying the line number only:

| Line | Content | Expected |
|---|---|---|
| 1 | valid `PreCompact` `auto` | kept (`attempts == 1`) |
| 2 | truncated JSON | dropped |
| 3 | trigger `sideways` | dropped |
| 4 | trigger `true` | dropped |
| 5 | naive timestamp `2026-10-05T10:14:00` | dropped |
| 6 | `transcript_path: 7` | dropped |
| 7 | a JSON array, not an object | dropped |
| 8 | valid `SessionStart` `compact`, space-in-path `transcript_path` | kept (`completed == 1` hooks-only) |
| 9 | `at: true` (bool where a timestamp belongs) | dropped |
| 10 | `at: 1728122400` (int where a timestamp belongs) | dropped |
