# Schema Contract: `dk.run.v3` — the headless run record, v3 projection

> Owned by DKDEVOPS-418 (this spec). The dk-os and rocksteady briefs consume it verbatim.
> Amended 2026-10-05 by X-2 (`compactions[].rereads_after`). Retargeted 2026-10-06 (brief
> "Retarget", D044): this contract and its golden vectors are what the feature delivers, in one
> PR to `release/3.0`.

## R0 — what DK-OS and Rocksteady pin

R0 has three parts:

| Part | Where | Delivered by |
|---|---|---|
| `schemas/dk.run.v3.json` | generated from `run_projection_schema(3)` | **this feature** (T019, T020) |
| the `dk.run.v3` golden vectors | `fixtures/contracts/dk-run-v3/v1.json` (+ `README.md`) | **this feature** (T043, FR-042) |
| `schemas/dk.run.sync.v3.json` | spec 030 S7 | **external dependency**: spec 030 S7, T070/T071, owner 030's. It consumes this feature's `_WIRE[3]`; the #505 amendment `f9dcd680` makes its `run` this contract |

**DK-OS pins the `release/3.0` merge commit, never a branch SHA.** This branch is stacked on open
PRs (#525–#528, #492, #531/#537), and its commits change when it rebases onto them.
`dk.run.v3.json` joins dkify's `PINNED` only after DK-OS pins it (030 FR-055).

## Purpose

One headless agent invocation as projected for a receiver that has negotiated v3: the
`dk.run.v2` projection plus truthful input accounting, compactions, an extension cohort stamp
and an agent profile. It is the `run` of `dk.run.sync.v3` (spec 030 S7, not built here).

## Storage

- **Backend**: JSON on the wire; the ledger keeps the source fields in SQLite `payload` JSON and
  `.dk/runs/<run_id>/run.json` (no migration).
- **Location**: `schemas/dk.run.v3.json`, generated from `dkify.run_sync.run_projection_schema(3)`
  through `dkify.schemas.EXPORTS["dk.run.v3"]`, drift-gated by `python -m dkify.schemas --check`.
- **Golden vectors**: `fixtures/contracts/dk-run-v3/v1.json` (T043): a pre-v3 record projected
  to v3, a Claude record with every new field (`rereads_after` an int and `null`), a non-Claude
  record with `null` cache counts, an observed-none record (`compactions: []`), each with its
  RFC 8785 bytes and `sha256`, plus invalid documents this schema rejects. A test fails when the
  projection's bytes stop matching. Recorded once here; DK-OS and Rocksteady vendor it.
- **Lifecycle**: versioned and additive. **Not** in `.dk/scripts/check-frozen-schemas.py`
  `PINNED` until DK-OS pins it (030 FR-055); joining is a separate PR.

## Canonical contract (verbatim, shared)

> `dk.run.v3` = `dk.run.v2` plus:
> - `tokens: {prompt, completion, thinking, cache_read, cache_write}`.
>   - `prompt` = uncached input tokens (the v2 meaning is unchanged).
>   - `cache_read` = cache-read input tokens.
>   - `cache_write` = cache-creation input tokens.
>   - `completion` excludes thinking, per DKOSPLAT-86.
>   - Context size = prompt + cache_read + cache_write. It is derived, never stored.
> - `compactions: [{at: ISO-8601, trigger: "auto"|"manual", tokens_before: int|null, tokens_after: int|null, rereads_after: int|null}]`
>   - `rereads_after` (optional; amendment X-2) = the number of distinct files read before that
>     compaction that are read again after it, within the same run. `null` when unknown.
> - `extensions: [{name, version, patch_sha: str|null}]`: the cohort stamp, e.g. `{name: "context-mode", version: "1.0.169", patch_sha: null}`.
> - `agent_profile: str|null`: the agent instance within a runtime, e.g. `"main"` for Rocksteady's OpenClaw main agent.
>
> `dk.run.sync.v3`: `run` is `dk.run.v3` instead of "identical to v2". `[FROZN]`/`[VERSN]`/`[ZVAL]`;
> v2 stays pinned and untouched; v3 joins PINNED only after DK-OS pins it; negotiation through
> `GET /v1/capabilities`.

## Binding encoding (what `run_projection_schema(3)` emits; JSON Schema 2020-12)

```json
{
  "schema":        {"const": "dk.run.v3"},
  "command":       {"type": "string", "pattern": "^dk-[a-z][a-z0-9-]*$"},
  "tokens":        {"type": "object", "additionalProperties": false, "properties": {
                     "prompt":      {"type": ["integer", "null"], "minimum": 0},
                     "completion":  {"type": ["integer", "null"], "minimum": 0},
                     "thinking":    {"type": ["integer", "null"], "minimum": 0},
                     "cache_read":  {"type": ["integer", "null"], "minimum": 0},
                     "cache_write": {"type": ["integer", "null"], "minimum": 0}}},
  "compactions":   {"type": ["array", "null"], "items": {"type": "object", "additionalProperties": false,
                     "required": ["at", "trigger", "tokens_before", "tokens_after"],
                     "properties": {
                       "at":            {"type": "string", "format": "date-time"},
                       "trigger":       {"enum": ["auto", "manual"]},
                       "tokens_before": {"type": ["integer", "null"], "minimum": 0},
                       "tokens_after":  {"type": ["integer", "null"], "minimum": 0},
                       "rereads_after": {"type": ["integer", "null"], "minimum": 0}}}},
  "extensions":    {"type": "array", "items": {"type": "object", "additionalProperties": false,
                     "required": ["name", "version", "patch_sha"],
                     "properties": {
                       "name":      {"type": "string", "minLength": 1, "maxLength": 200},
                       "version":   {"type": "string", "minLength": 1, "maxLength": 200},
                       "patch_sha": {"type": ["string", "null"], "pattern": "^[0-9a-f]{7,64}$"}}}},
  "agent_profile": {"type": ["string", "null"], "minLength": 1, "maxLength": 200}
}
```

Every other property is `run_projection_schema(2)`'s, unchanged.
`required = v2's required + ["compactions", "extensions", "agent_profile"]`. Within a
`compactions[]` entry `rereads_after` is optional; dkify's own capture always writes it.
dkify's Claude producer computes it from DKOSPLAT-87's tool-call reader (`tool_calls`, split at
each boundary's timestamp), counting as a file read exactly what `score_run` counts in
`files_read`. See `compaction-events.md` "Re-reads". It is a lower bound: a file read through a
tool that names no file, or through a shell command the parser cannot classify, is not counted.

## Fields added over v2

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `tokens.cache_read` | int \| null | no (key always emitted by dkify) | ≥ 0 | cache-read input tokens, every model |
| `tokens.cache_write` | int \| null | no (key always emitted by dkify) | ≥ 0 | cache-creation input tokens, every model |
| `compactions` | array \| null | yes | entries per above | `null` = not observable; `[]` = observed none |
| `extensions` | array | yes | entries per above | `[]` = no extension loaded; dkify 3.0 loads none, so it always writes `[]` |
| `agent_profile` | string \| null | yes | 1–200 chars | always `null` from dkify adapters |

dkify's v3 projection always emits all five `tokens` keys (`null` for unknown).

## Projection rules (`project_sync_run`)

| Version | `tokens` | `compactions` / `extensions` / `agent_profile` |
|---|---|---|
| 1, 2 | exactly the keys among `prompt`, `completion`, `thinking` that the record has — today's bytes | not emitted (`additionalProperties: false`) |
| 3 | all five keys, `None` for absent | record value, or `null` / `[]` / `null` for a pre-v3 record |

Every projection is validated by `run_sync._validate` before it is returned (`[ZVAL]`); an
invalid v3 projection raises and is never queued.

## Producer mappings (into the disjoint buckets)

The five `tokens` buckets are **disjoint**: `prompt + cache_read + cache_write` is the input,
and `completion + thinking` is the output. Each producer maps its own counts into them.

| Producer | `prompt` | `cache_read` | `cache_write` | `completion` | `thinking` | Delivered by |
|---|---|---|---|---|---|---|
| Claude Code (`--output-format json`) | Σ `modelUsage[*].inputTokens` | Σ `cacheReadInputTokens` | Σ `cacheCreationInputTokens` | Σ (`outputTokens` − `thinkingTokens`) | Σ `thinkingTokens` | this feature (T009); falls back to `usage` when `modelUsage` is incomplete |
| Codex (`codex exec --json`, `turn.completed.usage`) | `input_tokens` − `cached_input_tokens` − `cache_write_input_tokens` | `cached_input_tokens` | `cache_write_input_tokens` | `output_tokens` − `reasoning_output_tokens` | `reasoning_output_tokens` | **not this feature**: DKOSPLAT-90's v3 half; until then the codex adapter leaves `cache_read`/`cache_write` `null` |

**The codex row is the spec for DKOSPLAT-90's v3 half.** It was verified in dkify#530 against
`openai/codex@823ea830c0fd`. Codex's `input_tokens` **includes** both `cached_input_tokens` and
`cache_write_input_tokens`; codex's own test has 100 = 40 cached + 60 written. So its `prompt` is
the remainder, and passing `input_tokens` through as `prompt` would double-count the cache.
The mapping is the contract, and no producer of it exists yet: dkify#530, which carried the
`completion`/`thinking` split (the v2 part), was closed unported on 2026-10-08, and main reads
no Codex token usage. The rules every producer follows:
- **Input split.** If a cache count is not an `int` (`bool` rejected), or the remainder would be
  negative, `prompt` is `null`, never a clamp to `0`. The cache buckets keep whatever they could
  read.
- **Output split (DKOSPLAT-86's disjoint rule).** `completion = output − thinking` only when both
  are `int` and `0 ≤ thinking ≤ output`. Otherwise `completion` is the whole output and
  `thinking` is `null`.
- A count the producer does not report is `null`.

## Not on the wire (record-only, `result`)

`result.usage_source` (`"modelUsage" | "usage"`), `result.usage_basis` (`"session-cumulative"`,
only on resume), `result.compaction = {attempts, completed, source}`. `result` is not part of any
run projection. (`result.context_mode = {requested, loaded}` was US-4's, which is out of scope since
2026-10-06; dkify 3.0 never writes it.)

## Invariants

- v1 and v2 projections, the telemetry v1 scrub and the hosted result's `run` are byte-identical
  (RFC 8785) for a record with and without the new fields.
- Unknown is `null`, never `0` or `[]`.
- No path, file content or tool output appears in any field; `rereads_after` is a count.
- A pre-v3 record projects to a valid v3 document.

## Migration Notes

- No ledger migration: new `Run` fields default (`None`, `[]`, `None`) and SQLite stores them in
  `payload` JSON. `schemas/dk.run.v1.json` (the generated ledger-record schema) is regenerated
  additively in the same commit.
- Rollback: remove `_WIRE[3]` and `EXPORTS["dk.run.v3"]`; v1/v2 are unaffected by construction.

## Tags

`[FROZN]` `[VERSN]` `[ZVAL]` `[LOUD]` `[PRIVY]` `[NOLOG]` `[TYPED]`
