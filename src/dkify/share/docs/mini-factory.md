# mini-factory

The temporary runner that advances one approved dk mission through dkify tasks, OMP and qualified OpenHands lanes,
then hands ownership to the native services. dkify owns tasks and gates; the runner only executes.

## Entry point

```sh
uv sync --frozen
mini-factory --version
mini-factory --json status        # --json is a global flag, before the verb
mini-factory run --interval 15    # foreground loop; holds the exclusive lock
```

`--mission` defaults to the checkout's `packages/py/mini-factory/mission.yaml`. The state directory
`packages/py/mini-factory/.state/` is private, gitignored and owned by one process at a time.

## Key commands

| Command | Effect |
|---|---|
| `status` | read the checkpoint without effects; works offline |
| `run [--ticks N] [--interval S]` | foreground coordination loop |
| `pause` / `resume` / `cancel` | durable local controls consumed by the loop |
| `answer Q --decision-ref REF` | answer a bounded question; the decision must be recorded |
| `reconcile OP` | commit one pending transition after the operator read its native effect |
| `service render` / `install` / `uninstall` | the macOS LaunchAgent; uninstall preserves state |
| `handoff status` / `prepare` / `commit` / `reconcile` | drain and confirm a native ownership transfer |
| `mailbox threads` / `thread` / `create` / `post` / `receipts` / `inbox` / `reply` / `receipt` | the context mailbox |
| `session bootstrap` / `verify` | the owned qualification session identity |

## Notifications (ntfy)

The runner publishes lifecycle messages when `NTFY_TOKEN` is on the trusted host. `mission.yaml` names the server and
topic (for example `https://ntfy.example.com` and `mini-factory`); `NTFY_SERVER` and `NTFY_TOPIC` override them when
set, and your secret store supplies the token. The `.env.example` lists `NTFY_TOKEN`, `NTFY_SERVER` and `NTFY_TOPIC`.
The `dk-ntfy` skill is the subscribe/publish bridge.

## Recovery

- The lock is the exclusion; a second process refuses and names the incumbent.
- `pending` means a transition was journaled before its effect: read the native effect, then `reconcile`.
- A torn final journal line is preserved as `events.jsonl.torn.<length>`; never truncate accepted history.
- A crash after native acceptance during handoff is reconciled by `handoff reconcile`, not re-requested.

## Limits

No HTTP service, database or broker. No credentials in files, YAML, argv, logs or child environments. No dispatch
without recorded authority, budget and native-safety references.