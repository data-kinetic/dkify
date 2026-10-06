# Feature PR body — draft (T022, FR-040; retargeted 2026-10-06)

The feature ships as **one PR** from `feat/dkdevops-418-context-mode-pilot` to `release/3.0`,
titled `[DKDEVOPS-418] feat(run): dk.run.v3 — cache, compaction and extension accounting on every
headless Claude run` (brief "Retarget", D044). PR-C, PR-D and PR-E do not exist. T041 adds the
note on #526 and the changelog record; the Plane items are the operator's. The operator opens the
PR.

---

> **Stacked.** This PR includes #525, #526, #527 and #528 (DKOSPLAT-83…86), #492 and #531/#537
> (DKOSPLAT-87) until they merge to `release/3.0`.

## R0 — what DK-OS and Rocksteady pin

R0 has three parts:

- `schemas/dk.run.v3.json`: **this PR** (generated from `run_projection_schema(3)`, drift-gated).
- The `dk.run.v3` golden vectors, `fixtures/contracts/dk-run-v3/v1.json`: **this PR** (T043).
- `schemas/dk.run.sync.v3.json`: an **external dependency**, spec 030 S7 (T070/T071), owner 030's.
  The #505 amendment (`f9dcd680`, on `docs/030-spec-kit`) makes its `run` `dk.run.v3`.

**DK-OS pins the `release/3.0` merge commit of this PR, never a branch SHA.** This branch's
commits change when it rebases onto the PRs it is stacked on.

## Removed: the inert `claude.context_mode` opt-in

The config key, the capability flag and the `supports()` check landed ahead of a reader that will
now never land on 3.0 (the Context Mode pilot lane moved to dkify 3.6). A setting that is accepted
and ignored is worse than one that does not exist, so T044 removes them; `git grep -n context_mode
-- src` is empty.

## Every `"thinking"` in `src`, classified (`[WHOLE]`)

The record gained `tokens.cache_read` and `tokens.cache_write`. Every place in `src` that
names the token buckets is listed below, so a reviewer can see that none of them drops the
new counts by accident. `"thinking"` is the marker because it is the key every bucket list
spells out.

```console
$ git grep -n '"thinking"' -- src
src/dkify/distributor.py:720:        return {"prompt": self.prompt, "completion": self.completion, "thinking": thinking}
src/dkify/ledger/schema.py:97:    completion, thinking = tokens.get("completion"), tokens.get("thinking")
src/dkify/pipeline/auto.py:1209:    token_fields = ("prompt", "completion", "thinking", "cache_read", "cache_write")
src/dkify/run_sync.py:66:_TOKEN_KEYS = {1: ("prompt", "completion", "thinking"), 2: ("prompt", "completion", "thinking"),
src/dkify/run_sync.py:67:               3: ("prompt", "completion", "thinking", "cache_read", "cache_write")}
src/dkify/telemetry/project.py:51:        "thinking": tokens.get("thinking"),
src/dkify/telemetry/validate.py:96:_TOKEN_KEYS = ("prompt", "completion", "thinking")
```

| Hit | Class | Why it is right as written |
|---|---|---|
| `distributor.py:720` | pre-run estimate, not a record | `TokenEstimate.for_alias` quotes a budget before any run. It reads no envelope, so it has no cache count to carry. This feature does not touch the estimator |
| `ledger/schema.py:97` | output side only | `output_tokens()` is completion plus thinking, OTel's `gen_ai.usage.output_tokens`. Cache reads and writes are input. Their input-side sum is `TokenUsage.context_size` (FR-005), used by the OTLP span (T011) |
| `pipeline/auto.py:1209` | five-key, updated | the dk-auto parent rollup sums all five counts under the existing `None → 0` rule (FR-006, T012) |
| `run_sync.py:66` | three-key, frozen on purpose | `dk.run.v1` and `dk.run.v2` keep three buckets. `project_sync_run` rebuilds `tokens` per version, so v1/v2 are byte-identical with and without the new fields (FR-016, T004/T007, `[FROZN]`) |
| `run_sync.py:67` | five-key, new | the `dk.run.v3` projection carries all five (FR-015, T019/T020) |
| `telemetry/project.py:51` | three-key, frozen on purpose | `scrub_run()` projects the `dk.run.v1` telemetry whitelist (`contracts/dk.run.v1-telemetry.md`). That schema's `TokenUsage` rejects extra keys, and it is frozen. Proven unchanged on a record carrying every new field (FR-016, T008) |
| `telemetry/validate.py:96` | three-key, frozen on purpose | the runtime guard for that same `dk.run.v1` payload. It must agree with `schemas/dk.run.v1.json` (`tests/test_telemetry_schema.py`) |

Result: 7 hits. 2 are the new five-key lists. 3 are deliberately three-key, for frozen v1/v2 wire
and telemetry. 1 is output-only by definition, and 1 is an estimate outside the record. None
drops a cache count from a surface that should carry it.

## Not in this PR

- US-4 (Context Mode as an opt-in): moot on 3.0. Its design findings go to the 3.6 feature.
- US-5 (the replay pilot) and US-6 (the 3.5 blocker record, formerly PR-E / T039): moved to the
  3.6 feature.
