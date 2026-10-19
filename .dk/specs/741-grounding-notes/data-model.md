# Data model: 741-grounding-notes

## Area note (committed, `.dk/ground/<area>.md`)

| Field | From | Rule |
|---|---|---|
| area | the file's stem | `^[a-z0-9][a-z0-9-]*$`; any other file in `.dk/ground/` is ignored with a warning |
| facts | the file's `## <id>: <claim>` headings | in file order |

The grammar is `contracts/note-format.md`. Nothing in the file is generated except digests.

## Fact

| Field | Type | Rule |
|---|---|---|
| id | str | `[a-z0-9][a-z0-9-]*`, unique in its area; cited as `<area>/<id>` |
| claim | str | the rest of the heading line |
| line | int | the heading's line number |
| sources | list of source lines | from the heading to the next level-1 or level-2 heading |
| state | derived | the worst of its lines' states, in the order invalid, unsourced, unknown, stale, fresh |
| reasons | derived | every line's reasons, plus the fact's own |

## Source line

| Field | Type | Rule |
|---|---|---|
| label | `Sources` or `Proof` | the system's own files, or the evidence for an external fact |
| paths | list[str] | relative, no leading `/`, no `..`; a trailing `/` is a directory |
| symbols | list[str or null] | parallel to paths; shown, never checked |
| commit | str | 7–40 hex |
| digest | str or null | 12 hex; written by `dkify ground pin` only |
| line | int | its line number |
| state, reasons | derived | `contracts/seam.md`, `ground.check` |

### State of a source line

```
                     commit in the clone?
                    /                    \
                 yes                      no
                  |                        |
      every path at the commit?       digest on the line?
         /             \                /          \
       no              yes            no            yes
        |               |              |              |
    invalid     ids at HEAD equal   unknown    digest of HEAD's ids
                 and nothing dirty?              equal and nothing dirty?
                  /        \                      /          \
                yes         no                  yes           no
                 |           |                   |             |
               fresh       stale               fresh         stale
```

A path gone at HEAD is a difference (stale). A failed `git status` turns a line that would be fresh into `unknown`.

## Grounding cost record (`ground.usage`, run log, per checkout)

Appended to `.dk/runs/events.jsonl` through `dkify.emit.event("ground.usage", …)` by `scripts/run_usage ground`. One per feature, plus a new revision on `--recompute`. The token rules are 004's (`contracts/task-usage.md` of 004: once per API message id, a bucket is null unless every counted message carries it, never 0 for unknown).

| Field | Type | Rule |
|---|---|---|
| ts, event, message | emit's | `event` is `ground.usage` |
| schema | str | `dk.ground-usage.v1` |
| revision | int | 1, then +1 per `--recompute` |
| feature | str | the feature measured |
| agent_session_id | str or null | from the newest `feature.new` event for the feature |
| window | `{started_at, ended_at}` or null | UTC RFC 3339: the last user prompt before the end of the second `feature.new` was recorded in (the event's time has whole seconds, transcript lines have milliseconds), and the first write of `.dk/specs/<feature>/spec.md` after that prompt |
| messages | int or null | API messages counted, main session and subagents |
| tokens | `{prompt, completion, thinking, cache_read, cache_write}` | ints or nulls |
| models | list[str] or null | model ids seen in the window |
| claude_version | str or null | from the last counted line |
| unmeasured | str or null | one of `no-feature-new`, `no-session-id`, `transcript-missing`, `spec-write-not-found`, `window-empty` |

Nothing from a transcript enters the record except counts, model ids, the version and timestamps.

## `feature.new` event (changed)

Gains `agent_session_id`: `CLAUDE_CODE_SESSION_ID`'s value, or null. Add-only; every other field is as before.
