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
  - `handled`: the drain's report — `accepted` (this drain), `pending`, `stranded`, the
    totals held as `conflicted`, `rejected` and `unconfirmed`, `recovered` (finished ledger runs
    the pass queued because nothing had, #484 — 0 here: the script queues every run itself),
    `held` (`run_id`, `state`, DK-OS's
    `reason`) for rows this drain conflicted or rejected, and `remedy` when it stopped
    sending to a destination.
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
5. A `400` (here: a `content_hash` that is not the digest of `run`) marks the row
   `rejected` with DK-OS's reason; it is never sent again either.
6. A `403` naming the missing scope `dkos:runs:write` stops the drain for that org: the
   rest of its rows are not sent, stay pending, and the remedy names the scope and
   `dkify auth login`. Once the scope is granted, they drain.
7. A row queued as `dk.run.sync.v1` by dkify before #480 (for Carbon's
   `/orgs/:org/runs/sync`) goes out as `dk.run.sync.v2` under the `mutation_id` it was
   first queued with.
8. A feature state that returns to one DK-OS already accepted (#483). The destination
   advertises `dk.run.sync.v2`, so run-10 carries the `feature` section for `007-demo`:
   state X is stored, a ticked task makes state Y (a new key), then unticking it brings X
   back. X's first key would be replayed and DK-OS would stay at Y, so the return goes
   out as recurrence 1: X's `run`, `feature` and `content_hash` under a key of its own,
   stored rather than replayed, and the loopback DK-OS converges on X. Saving X once more
   sends nothing. Only ACCEPTED states count; a state queued and never sent is superseded.

Held rows are cleared with `dkify runs sync --discard conflicted|rejected|unconfirmed|stranded`,
or re-queued with their bytes unchanged by `--retry rejected|unconfirmed`. A 200 whose
receipt dkify cannot match is held as `unconfirmed`, never `rejected`: re-sending the
same bytes is a replay.
The `mutation_id` dkify derives covers `run` and, when present, the `feature` section,
so the same run with a newer feature snapshot is a new mutation, never a second body
under one key.

## Redaction and normalization [NOLOG]

Recorded headers are `Accept`, `Authorization`, `Content-Type`, `Idempotency-Key`,
`User-Agent` and `X-DKOS-Org`. Any other request header fails the test. Transport
headers (`Host`, `Content-Length`, `Accept-Encoding`, `Connection`) are ignored.

| value | recorded as | sent |
|---|---|---|
| `Authorization` | `Bearer <REDACTED>` | the bearer token, which is never written to the fixture |
| `mutation_id`, and `Idempotency-Key` | `<mutation:N>` | a UUID (uuid5 over the endpoint, whose loopback port is random), numbered in order of first appearance |
| `User-Agent` | `dkify/<version>` | `dkify/` followed by the release |

Because mutation ids are redacted, the test pins the real keys instead, derived from the
recorded bytes for a fixed binding (`PINNED_KEYS`, `PINNED_RECURRENCE` in
`tests/test_dkos_run_sync_contract.py`): every run's first key is the one `envelope`
derived before `recurrence` existed, and run-10's return is pinned as recurrence 1. A new
run id in the fixture must have its key pinned there too.

The test also checks, before normalizing, that each `Idempotency-Key` equals its body's
`mutation_id`, that the body bytes are the RFC 8785 form of the body, and that
`content_hash` is the RFC 8785 digest of `run` (everywhere but the deliberate 400).

## Changing it

For a deliberate wire change, regenerate the fixture and review the diff:

```bash
DKIFY_REGENERATE_CONTRACT_FIXTURES=1 .dk/.venv/bin/pytest tests/test_dkos_run_sync_contract.py
```

If DK-OS has to change too, write `v2.json` alongside this file and point the test's
`FIXTURE` at it, rather than editing `v1.json`.

## Live staging recordings

`v1.json` is recorded against a loopback DK-OS. A live recording shows the same semantics
from DK-OS staging itself (US-13), made by the client that shipped:

```bash
DK_API_BASE=https://api.staging.datakinetic.com \
    .dk/.venv/bin/python scripts/record-dkos-run-sync-live.py --image <DK-OS api image>
```

It is opt-in and needs a human: run it from a checkout enrolled with staging whose
credential carries `dkos:runs:write`. It refuses unless `DK_API_BASE` is
`https://api.staging.datakinetic.com` and the enrollment names that endpoint, and it queues
its runs in a scratch store, so the checkout's own queue is untouched. DK-OS does not report
its image over the API: read it from the staging `api` pod and pass it as `--image`.

It writes `live-staging-<date>.json` (`schema: dk.dkos-run-sync.live.v1`) here with three
interactions, each one `dkify runs sync` drain of a run id of its own:

- (a) a new run is stored: `200`, `replayed: false`;
- (b) the identical bytes re-sent (the accepted row put back to `pending`, as a lost
  receipt leaves it): `200`, `replayed: true`;
- (c) the same key with other bytes (`run.attempt` + 1): `409 idempotency_key_reused`,
  held as `conflicted` and named in the report's `held` list.

Redaction is `v1.json`'s — `Bearer <REDACTED>`, `<mutation:N>`, `dkify/<version>` — and
the `GET /v1/session` body, which names the principal and its memberships, is not recorded.
A recording that holds the token anywhere is refused before it is written. One that does
not show (a), (b) and (c) is kept as `*.failed.json` for review and gets no row below.
`coverage` records what authenticated `GET /v1/capabilities` answered; the script's runs
carry no feature section, so a recording covers bare-run envelopes and says so.

`tests/test_dkos_run_sync_live_fixture.py` checks every committed `live-staging-*.json`
offline: its shape, the staging host, (b), (c) and the held list, the redaction, and its
row below. Until one is committed that test skips and names why. The skip is not a pass.

The script adds one row per recording:

| date | recording | DK-OS image | dkify | coverage |
|---|---|---|---|---|
