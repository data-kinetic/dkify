# Contract: the command lines

## `dkify ground status [<area> …]`

Help: `ground: status: every grounding fact and whether it can be trusted; pin: add content digests so facts survive a squash merge`.

Reads `.dk/ground/*.md` (`contracts/note-format.md`), judges every source line with `ground.check` (`contracts/seam.md`), and reports every fact of the named areas, or of all areas.

**Human output**: one line per fact, the state first, in capitals, padded to 9 characters and followed by one space, then `<area>/<id>`, two spaces, the claim. A fact that is not fresh gets one line per reason, indented by 12 spaces. Then one summary line.

```
FRESH     scheduler/cron-update-merges-delivery  `cron.update` merges `delivery` and keeps `toolsAllow` across a payload kind change
STALE     scheduler/release-event-is-generic  a release leaves only a generic event
            src/release/events.py changed since 4230778
UNKNOWN   workboard/comment-rpc  the Workboard has no comment CLI; the `workboard.cards.comment` RPC works
            commit 20f3da6 is not in this clone
ground: 3 facts in 2 areas — 1 fresh, 1 stale, 1 unknown, 0 invalid, 0 unsourced
```

**JSON** (`dkify --json ground status`): the `result` line is

```json
{"event": "result",
 "areas": ["scheduler", "workboard"],
 "facts": [
   {"area": "scheduler", "id": "release-event-is-generic", "claim": "a release leaves only a generic event",
    "file": ".dk/ground/scheduler.md", "line": 12, "state": "stale",
    "reasons": ["src/release/events.py changed since 4230778"],
    "sources": [{"label": "Sources", "paths": ["src/release/events.py"], "symbols": [null],
                 "commit": "4230778", "digest": null, "line": 14, "state": "stale",
                 "reasons": ["src/release/events.py changed since 4230778"]}]}
 ],
 "counts": {"fresh": 1, "stale": 1, "unknown": 1, "invalid": 0, "unsourced": 0}}
```

Facts appear in file order, files in area order. `reasons` on a fact is every line's reasons, in line order, plus the fact's own (`no Sources or Proof line`, a duplicate id, a malformed line).

**Exit codes**:

| Code | When | Message |
|---|---|---|
| 0 | every reported fact is fresh | the summary line |
| 1 | any reported fact is not fresh | the summary line |
| 2 | a named area has no note file | `error: no grounding note for <area>; areas: <a>, <b>` (or `areas: none`) |
| 3 | no area note exists at all, and none was named | `ground: no notes yet (.dk/ground/<area>.md; dkify path templates/ground.md)` |
| 2 | not inside a dkify project | the usual `paths.no_project()` message |

It writes nothing and records no event other than the result. It makes at most two git calls (`git cat-file --batch-check`, `git --no-optional-locks status`), and none when no fact has a source line.

## `dkify ground pin [<area> …]`

For every source line of the named areas, or of all areas, that has no digest, whose commit is in the clone, and whose cited paths all exist at that commit: writes ` (digest <12 hex>)` after the commit. Nothing else in the file changes, byte for byte. Each changed file is written to a temporary file beside it, then renamed over it.

Lines it leaves alone, and why, are not errors: already pinned; commit not in the clone; a path not at the commit; malformed.

**Output**: `emit.event("ground.pin", …)` per file it changed, `pinned <n> line(s) in .dk/ground/<area>.md`, then the result:

```json
{"event": "result", "pinned": 3, "files": [".dk/ground/scheduler.md"], "left": 1}
```

Human: `ground: pinned 3 source line(s) in 1 file; 1 left as it is (dkify ground status says why)`.

**Exit codes**: 0 (also when nothing needed pinning), 2 for an unknown area or no project, 3 when there are no notes. Two git calls at most.

## `dkify feature new` (changed)

The `feature.new` event gains `agent_session_id`: the value of `CLAUDE_CODE_SESSION_ID`, or `null` when it is not set or empty. Nothing else changes; the result line is unchanged.

```json
{"ts": "2026-10-20T01:11:11+0200", "event": "feature.new", "feature": "741-grounding-notes",
 "dir": ".dk/specs/741-grounding-notes", "branch": "741-grounding-notes",
 "agent_session_id": "00000000-0000-4000-8000-0000000000a1", "message": "feature 741-grounding-notes: …"}
```

## `run_usage ground` (repository-only)

```
uv run --project <dkify checkout> python <dkify checkout>/scripts/run_usage ground --feature <name> [--recompute] [--json]
```

Run from the project whose `.dk/runs/events.jsonl` holds the `feature.new` event. Reads the newest `feature.new` event for `<name>`, the session's Claude Code transcript (`$CLAUDE_CONFIG_DIR/projects`, else `~/.claude/projects`), and appends one `ground.usage` event through `dkify.emit` (`data-model.md`). With a `ground.usage` already recorded for the feature, it prints that one and appends nothing, unless `--recompute` (then a new revision).

**Human output**: `<feature> grounding: <total> input (<prompt> uncached), <completion> output, <messages> messages, <minutes> min before the first spec write`, or `<feature> grounding: unmeasured (<reason>)`.

**Exit codes**: 0 measured; 1 unmeasured (the record is still appended, with its reason); 2 not inside a dkify project, or `DKIFY_NO_EVENTS` set (the record would be dropped).

Like 004's capture, nothing from a transcript enters the record except counts, model ids and timestamps: no path, command or text.

## Codex allow rule

`src/dkify/share/hooks/codex-dkify.rules` gains:

```
prefix_rule(pattern = ["dkify", "ground", "status"], decision = "allow", justification = "dkify: grounding notes (read-only)")
```

`dkify ground pin` writes files, so it keeps Codex's normal prompt.
