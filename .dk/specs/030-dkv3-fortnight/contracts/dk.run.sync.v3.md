# Schema Contract: `dk.run.sync.v3` (Stage 7)

## Purpose

The operational run-sync envelope sent to DK-OS `POST /v1/run-sync`. It is v2 plus stage
closure and evidence in the feature section, sent **only** to a binding whose recorded
capabilities listed v3. `[FROZN]` `[VERSN]` `[ZVAL]`

## Storage

- **Location**: `schemas/dk.run.sync.v3.json`, generated from code: `_WIRE[3]` in
  `run_sync.py` and `EXPORTS["dk.run.sync.v3"] = sync_schema(3)`.
- **Lifecycle**: new file. `dk.run.sync.v2.json` is pinned and untouched. The v3 file joins
  `PINNED` in `.dk/scripts/check-frozen-schemas.py` **only after DK-OS pins it** (FR-055).

## Fields

| Field | v2 | v3 |
|---|---|---|
| `schema` | const `dk.run.sync.v2` | const `dk.run.sync.v3` |
| `mutation_id`, `content_hash`, `run` | as v2 | identical to v2 (`run` stays `dk.run.v2`) |
| `feature` | optional; `stage_status` is `dk.stage-status.v1` | optional; `stage_status` is **`dk.stage-status.v2`**; `graph` unchanged |

There is no dkify version field. The version stays in `User-Agent: dkify/<version>` only
(policy decision; DK-OS reads it at `run-sync.service.ts:89`).

## Negotiation

```
mesh enroll → GET {api_base}/v1/capabilities (X-DKOS-Org)
  body.schemas ∋ "dk.run.sync.v3"                          → binding.run_sync = "dk.run.sync.v3"
  else body.schemas ∋ "dk.run.sync.v2" and runSyncFeature  → "dk.run.sync.v2"   (today)
  else / no answer                                          → "dk.run.sync.v1"   (today)
enqueue: version = {v1:1, v2:2, v3:3}[binding.run_sync]; the feature section is built
         only for v2/v3; v3 uses to_dict_v2
```

## Invariants

1. For every binding that did not record v3, the envelope bytes are identical to today's
   fixture (`fixtures/contracts/dkos-run-sync/v1.json`). This is the planted-violation target.
2. The idempotency key derivation is unchanged: `uuid5(NAMESPACE_URL, binding + keyed)`.
   `keyed` covers the whole v3 feature section, so a closure change is a new key (the #483
   recurrence rule applies unchanged).
3. A binding enrolled before DK-OS ships v3 keeps v2 until `dkify mesh enroll` is re-run. That
   is the documented upgrade step.

## Cross-repo half (not claimed here)

DK-OS vendors both schemas, advertises `dk.run.sync.v3` and `dk.stage-status.v2`, and accepts
v2 and v3 discriminated by `schema`. Its exit gate is its own. In the addendum plan it is an
explicit unchecked box.
