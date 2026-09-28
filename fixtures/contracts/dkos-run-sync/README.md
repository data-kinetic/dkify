# DK-OS run-sync contract fixture

`v1.json` is what dkify's operational run sync (`dkify.operational_sync`, the queue
`dkify runs sync` drains) actually sends to DK-OS `POST /v1/run-sync` (#480), recorded
from the real client against a loopback DK-OS by `tests/test_dkos_run_sync_contract.py`.
The test fails if the client's wire differs from this file, so the file changes only when
the wire does. It is the sibling of `../dkos-mesh-client/v1.json` (#479).

The loopback server (`tests/dkos_run_sync_stub.py`) implements DK-OS T028's replay: an
identical re-send of a `mutation_id` by the same principal returns the first receipt with
`replayed: true` and writes nothing; the same `mutation_id` with other bytes is
`409 {"error": "conflict", "reason": "idempotency_key_reused"}`.

DK-OS can pin it the way it pins the mesh fixture: replay each `request` against the API
and check that the answer has the shape of its `response`.

## Format (`schema: dk.dkos-run-sync.v1`)

- `wire`: `POST {api_base}/v1/run-sync`, the org header (`X-DKOS-Org`) and the slug the
  recording used (`acme`), what the `Idempotency-Key` is (the envelope's `mutation_id`),
  and the body (`dk.run.sync.v2`, sent as its RFC 8785 bytes).
- `interactions[]`: one `dkify runs sync` drain each, in order.
  - `name`, `setup`: what was queued, and what the server was told to do first.
  - `exchanges[]`: every HTTP request the drain made, with the `response` (`status`,
    `body`) it got. Error bodies are DK-OS's flat `{error, ...}`.
  - `request`: `method`, `path`, `headers`, `body` (parsed JSON, or `null`).
  - `handled`: the drain's report — `accepted`, `pending`, `conflicted`, and `conflicts`
    (`run_id`, DK-OS's `reason`) when a row was conflicted by that drain.
- `notSent[]`: drains that refuse before sending. An enrollment made before #479 has no
  DK-OS org slug; its rows stay pending and the report carries the remedy.

What the interactions pin:

1. The first send confirms the slug once (`GET /v1/session` with `X-DKOS-Org`; fail
   closed, remembered for the process) and stores the run.
2. A `503` leaves the row pending; the next drain sends the identical request.
3. A receipt lost after DK-OS stored the run: the re-send gets `replayed: true`, which
   counts as synced.
4. A `409 idempotency_key_reused` marks the row `conflicted` with that reason. It is
   never sent again; the next drain makes no request.
5. A row queued as `dk.run.sync.v1` by dkify before #480 (for Carbon's
   `/orgs/:org/runs/sync`) goes out as `dk.run.sync.v2` under the `mutation_id` it was
   first queued with.

## Redaction and normalization [NOLOG]

Recorded headers are `Accept`, `Authorization`, `Content-Type`, `Idempotency-Key`,
`User-Agent` and `X-DKOS-Org`. Any other request header fails the test. Transport
headers (`Host`, `Content-Length`, `Accept-Encoding`, `Connection`) are ignored.

| value | recorded as | sent |
|---|---|---|
| `Authorization` | `Bearer <REDACTED>` | the bearer token, which is never written to the fixture |
| `mutation_id`, and `Idempotency-Key` | `<mutation:N>` | a UUID (uuid5 over the endpoint, whose loopback port is random), numbered in order of first appearance |
| `User-Agent` | `dkify/<version>` | `dkify/` followed by the release |

The test also checks, before normalizing, that each `Idempotency-Key` equals its body's
`mutation_id`, that the body bytes are the RFC 8785 form of the body, and that
`content_hash` is the RFC 8785 digest of `run`.

## Changing it

For a deliberate wire change, regenerate the fixture and review the diff:

```bash
DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dkos_run_sync_contract.py
```

If DK-OS has to change too, write `v2.json` alongside this file and point the test's
`FIXTURE` at it, rather than editing `v1.json`.
