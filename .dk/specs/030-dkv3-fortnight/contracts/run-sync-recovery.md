# Contract: run sync — recurrence key and recovery pass (Stage 4)

`dk.run.sync.v2` is unchanged on the wire. This contract covers only local queue behaviour
and the `dkify runs sync` report. `[FROZN]` `[IMMUT]` `[IDMPT]`

## Key derivation (`run_sync.envelope`)

```
keyed        = content_hash([run, feature])                          # recurrence == 0 (every existing key)
keyed        = content_hash([run, feature, {"recurrence": n}])       # recurrence  > 0
mutation_id  = uuid5(NAMESPACE_URL, binding + keyed)
```

## Enqueue decision (`operational_sync._already_queued`)

| Existing rows for (run, destination) with this key | Decision |
|---|---|
| none | queue (`recurrence = 0`) |
| `pending` | dedupe |
| `superseded` | revive to `pending` (today's behaviour) |
| `accepted`, and no later accepted row with a different key | dedupe (identical re-save) |
| `accepted`, and a later accepted row with a different key | **re-envelope** with `recurrence = count(accepted)`, then apply this table to the new key |

## Recovery pass (`operational_sync.sync`)

Before draining, the pass enqueues every ledger run that is ended, not a dry run, and has no
row for the bound destination. It runs with `detach=False`, and it is idempotent.

`dkify runs sync --json` report fields: the existing `accepted, pending, stranded, conflicted,
rejected, unconfirmed`, plus **`recovered`** (int). The exit code is unchanged: 1 while
anything is pending or held.

## Save-time message (`ledger/store.py`)

```
fleet: operational export is pending (<ExceptionClass>); local run retained — run `dkify runs sync` to send it
```

It prints the exception class only, never its message, because the message can carry paths
(`[NOLOG]`).

## Live recording

- **Script**: `scripts/record-dkos-run-sync-live.py`. It refuses to run unless the host of
  `DK_API_BASE` is `api.staging.datakinetic.com`.
- **Output**: `fixtures/contracts/dkos-run-sync/live-staging-<YYYY-MM-DD>.json`.
- **Redaction**: the same rules as `v1.json`. The bearer becomes `<REDACTED>` and keys become
  `<mutation:N>`.
- **Interactions**: (a) accepted with `replayed: false`, (b) replayed with `replayed: true`,
  (c) 409 `idempotency_key_reused`, with `held` naming it.
- **README row**: date, the DK-OS image SHA observed, and the dkify version.
- **Offline test**: `tests/test_dkos_run_sync_live_fixture.py`.
