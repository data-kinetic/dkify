# Data model: 741-grounding-notes

The note format and fact states are v3.9's (`contracts/note-format.md`, `src/dkify/ground.py`). This feature adds one record.

## `ground.usage` (`dk.ground-usage.v1`)

One line in the measured project's `.dk/runs/events.jsonl`, appended by `scripts/ground_cost.py` through `emit.event` (so it also carries `ts`, `event` and `message`).

| Field | Type | Meaning |
|---|---|---|
| `schema` | `"dk.ground-usage.v1"` | |
| `revision` | int ≥ 1 | 1, then +1 per `--recompute` |
| `feature` | string | the feature whose `spec.md` ends the window |
| `agent_session_id` | string | the Claude Code session measured |
| `window` | `{started_at, ended_at}` RFC 3339, or null | null when unmeasured before a window is found |
| `messages` | int or null | API messages counted, once per `message.id` |
| `tokens` | `{prompt, completion, thinking, cache_read, cache_write}`, each int or null | `dkify.usage.BUCKETS`; null when unknown, never 0 |
| `model_id`, `models` | string or null; list or null | as `dkify usage` reports them |
| `claude_version` | string or null | |
| `usage_basis` | string | `dkify.usage.USAGE_BASIS` |
| `unmeasured` | null, or one of `transcript-missing`, `prompt-not-found`, `spec-write-not-found`, `window-empty` | why there is no count |

Nothing from a transcript enters the record except counts, model ids, the version and timestamps.
