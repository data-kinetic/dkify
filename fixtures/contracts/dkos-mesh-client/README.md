# DK-OS mesh client contract fixture

`v1.json` is what dkify's hosted-mesh client (`dkify.mesh.backends.http.HttpBackend`)
actually sends to DK-OS `/v1/mesh`, recorded from the real client against a loopback
server by `tests/test_dkos_mesh_client_contract.py`. The test fails if the client's wire
differs from this file, so the file changes only when the wire does.

DK-OS pins it in `apps/api/test/mesh/dkify-client.contract.test.ts`: replay each
`request` against the API and check that the answer has the shape of its `response`.
That replaces the adapter that rewrote the 2.5.1 client's `/orgs/:org/mesh/*` paths.

## Format (`schema: dk.dkos-mesh-client.v1`)

- `wire`: the base path (`{api_base}/v1/mesh`), the org header (`X-DKOS-Org`), and the
  org slug the recording used (`acme`).
- `interactions[]`: one per client call, in order.
  - `name`, `call`: what the client was asked to do.
  - `exchanges[]`: every HTTP request the call made, each with the canned `response`
    (`status`, `body`) it received. Error bodies are DK-OS's flat `{error, ...}`.
  - `request`: `method`, `path`, `query` (decoded, values as strings), `headers`,
    `body` (parsed JSON, or `null`).
  - `handled`: what the client did with the response: `returns` (a summary of the
    value) or `raises` (exception class, `kind`, and `currentRevision` for a conflict).
- `notSent[]`: operations the client refuses before sending, because DK-OS does not
  define them. They raise "not available on this control plane".

Recorded headers are `Accept`, `Authorization`, `Content-Type`, `Idempotency-Key`,
`If-Match`, `User-Agent` and `X-DKOS-Org`. Any other request header fails the test.
Transport headers (`Host`, `Content-Length`, `Accept-Encoding`, `Connection`) are
ignored. Three values are normalized:

| header | recorded as | sent |
|---|---|---|
| `Authorization` | `Bearer <REDACTED>` | the bearer token, which is never written to the fixture [NOLOG] |
| `Idempotency-Key` | `<uuid>` or `<sha256>` | a random UUID per write, or `sha256:<64 hex>` |
| `User-Agent` | `dkify/<version>` | `dkify/` followed by the release |

The last two interactions are the offline queue. A write that gets a `503` is queued
and the command succeeds. `sync()` then replays it with the same `Idempotency-Key`
and body; the test checks that the two keys are equal.

## Changing it

For a deliberate wire change, regenerate the fixture and review the diff:

```bash
DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dkos_mesh_client_contract.py
```

If DK-OS has to change too, write `v2.json` alongside this file and point the test's
`FIXTURE` at it, rather than editing `v1.json`. A DK-OS build pinned to `v1` then keeps
passing until it moves.
