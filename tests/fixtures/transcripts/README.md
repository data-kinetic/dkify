# Transcript fixtures for `run_usage` capture (structure only)

Each case directory is a tiny fake projects root: point the reader at `<case>/projects` as
`CLAUDE_CONFIG_DIR/projects`. Layout is Claude Code's own:
`projects/<encoded-cwd>/<session>.jsonl` and `projects/<encoded-cwd>/<session>/subagents/agent-<id>.jsonl`
(+ `agent-<id>.meta.json`). `expected.json` holds the hand-checked answers per case.

## Source and reduction

The structure was derived from real Claude Code transcripts on a developer Mac. This committed copy is
de-identified: timestamps were shifted by a per-case constant to a synthetic baseline (durations and ordering are
preserved), identifiers, paths and UUIDs were rewritten, and message text, thinking, tool results, prompts and other
payloads were dropped. Usage counters are retained as non-content test vectors. No real transcript content or dates
remain. Case directories are named for the Claude Code version whose writer produced the source structure.

Kept per line: `type`, `subtype`, `timestamp` (shifted to a synthetic baseline), `isSidechain`, `agentId`, `sessionId`, `version`,
`uuid`/`parentUuid`/`logicalParentUuid`, `requestId`, `isCompactSummary`, `compactMetadata`
(trigger, preTokens, postTokens, durationMs, cumulativeDroppedTokens, preserved uuids),
`message.id/model/role` and `message.usage` (every number exact, including the repeated usage that one
API message writes on each of its content-block lines, and the placeholder `output_tokens` on early
lines), content blocks reduced to `{type}` (+ `id`, `name`, synthetic `input` for `tool_use`),
`attachment.type`, and for `deferred_tools_delta` only the Context Mode tool names, at most five
built-in names, and `failedMcpServers` / `pendingMcpServers` (names replaced by `fixture-server-N`).

Dropped: message text, thinking, tool results, prompts, snapshots, every other attachment payload,
bookkeeping line types (queue, mode, title, ...), `preCompactDiscoveredTools`.

Rewritten: session ids `00000000-0000-4000-8000-0000000000a1`..`a6`; agent ids `afixture0000000a`..`c`;
message ids `msg_fixture_NNNN`; request ids `req_fixture_NNNN`; tool ids `toolu_fixture_NNNN`; uuids remapped
consistently (parent links preserved); `cwd` is `/repo` (`/repo/wt/T002` for the worker); `gitBranch` is `fixture`.

Synthetic tool inputs: `Read` is `{"file_path": ...}` under `/repo/src` or `/repo/docs`; `Bash` is
`cat <file>` or `sed -n '1,20p' <file>`; each real verify call is
`cd /repo/wt/T002 && /path/to/dk task verify T002`; every other tool is `{}`.
Files: a = `/repo/src/CANARY-7f3a9e.py`, b = `/repo/src/b.py`, c = `/repo/docs/CANARY-7f3a9e.md`,
d = `/repo/src/d.py`.

Canary: the literal `CANARY-7f3a9e` is in a Read path, in Bash commands, and in a `description`
(a Bash input in the transcripts; the meta file in the subagent cases) of every case. No capture,
export or record may ever contain it.

## Cases

| Case | Source version | Shape |
|---|---|---|
| `2.1.288-worker` | 2.1.288 | session `a1`: a main-file slice plus the worker subagent file (46 lines, 8 messages) holding one `task verify T002` call; `meta.json` says `dk-worker-mid T002` |
| `2.1.288-worker/projects/-decoy` | 2.1.288 | session `a2`: the same worker structure with its own verify call for `T002`, same timestamps, token numbers shifted (input +7, cache read +1000 per line), and a main file that announces a plugin cohort. **Capture must never open any file of it** (listed in `expected.json` under `decoy`). |
| `2.1.289-context-mode` | 2.1.289 | main file, a plugin cohort announced (31 tools in the source, 10 kept), one manual compaction |
| `2.1.289-context-mode-failed` | 2.1.289 | planted: the structure of the case above with the server listed in `failedMcpServers` |
| `2.1.290-plain` | 2.1.290 | main file, no plugin cohort, one manual compaction |
| `2.1.290-subagent-compaction` | 2.1.290 | session `a5`: a minimal main file plus a subagent file (412 lines, every line `isSidechain: true`) holding one auto compaction (968347 -> 13887); some messages carry no `thinking_tokens`, so the thinking bucket is `null` |

## Planted parts (not in the sources)

- `2.1.289-context-mode`, `-failed`, `2.1.290-plain`: the sources had too few tool calls and no
  assistant message after the boundary, so synthetic assistant messages (ids `msg_fixture_02xx`,
  `03xx`) were added: reads of a, b, c before the boundary; a, b, a, d after (the d read is a two-line message), then one `task verify T900` call, then a final text message after
  the window. Plus, in `-context-mode` (and `-failed`), a large message before the window start.
  These are the same planted lines in each case.
- One real assistant message in each of those three cases is flagged `isSidechain: true` inside the
  main file (`...0204` / `...0303` style ids): a main-file reader must skip it.
- `2.1.290-subagent-compaction`: the verify call for `T900` replaces one real shell call after the
  boundary; messages after it are outside the window. Shell reads cycle a, b, c before the
  boundary and a, b, a, d after it.
- Within one message id the usage repeats on each line (and early lines carry a placeholder
  `output_tokens`); summing per line over-counts: see `per_line_cache_read` against `tokens.cache_read`.

## Expected answers (`expected.json`)

Computed by an independent script from the finished files, then checked by hand on the small cases
(`2.1.290-plain`: 9 messages, completion 125+284+48+56+32+36+39+110+28 = 758, thinking 333).
Per case: `session_id`, `files` (relative to the case), `window`, `verify_file`, `verify_calls`,
`context`, `messages` (distinct message ids with usage in the window, sidechain rule applied by
file kind), `tokens` (once per message id, from its last line), `per_line_cache_read`,
`compactions` (`at`, `trigger`, `tokens_before`, `tokens_after`, `rereads_after` = distinct files read
before AND after the boundary, in the window), `model_id`, `claude_version`.
Known re-reads: every compaction case reads a, b, c before and a, b, d after, so `rereads_after` is 2
(a is read twice after: a count is per distinct file).
