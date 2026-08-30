# dk-cf runtime

The Python Plaid integration behind the `cf.*` commands. Bash-native everywhere else in the
pack; Plaid ships an SDK, so this one layer is Python.

## Install

```bash
bash .dk/scripts/bash/setup-runtime.sh    # builds .dk/.venv and installs every pack's deps
```

One interpreter serves every pack. A second venv under `runtime/.venv` is the state that
migration ended: it is not the interpreter `make test` uses, so a suite can pass under one and
the commands fail under the other.

## Run (the commands call these for you)

```bash
.dk/.venv/bin/python -m cf link         # local Plaid Link server
.dk/.venv/bin/python -m cf sync         # pull balances + transactions
.dk/.venv/bin/python -m cf reconcile    # financing inflows vs bank
.dk/.venv/bin/python -m cf validate     # finance figures vs bank
.dk/.venv/bin/python -m cf close 2026-01
.dk/.venv/bin/python -m cf spend 2026-01
.dk/.venv/bin/python -m cf runway --months 6
```

## Tests

```bash
make test                                        # registers every pack's suite
.dk/.venv/bin/python -m pytest tests -q          # from this directory
```

`tests/README.md` records what the suite covers, and — more usefully — the suites from the
deployment this pack was ported from that are **not** here, with the module or fix each one
needs before it can be.

## Shared base

Generic config/path/env/report plumbing is NOT duplicated here — it comes from the shared
`dk_runtime` base (vendored into projects at `.dk/runtime-base/`). `setup-runtime.sh` puts it
on the venv's import path. The thin glue that builds `PackContext("cf")` and re-exports the
path helpers lives in `cf/_ctx.py`. Do not reintroduce a local config.py/db.py for plumbing.

## Modules

| Module | Role |
|---|---|
| `_ctx.py` | Thin glue over `dk_runtime.PackContext` — roots, config, env, output dirs |
| `config.py` | Plaid credential loader (reads PLAID_* via the pack context) |
| `client.py` | Build an authenticated `PlaidApi` (sandbox / production) |
| `tokens.py` | Access-token + cursor store (`secrets/tokens.json`, 0600) — Plaid-specific, kept |
| `store.py` | SQLite cache of accounts + transactions (`data/store.db`) — Plaid-specific, kept |
| `link_server.py` + `templates/index.html` | Plaid Link flow → exchange → save token |
| `sync.py` | `accounts_balance_get` + `transactions_sync` cursor loop → store |
| `reconcile.py` | Match deposits to expected financing inflows |
| `categorize.py` | Spend categorization (rules + Plaid PFC) |
| `close.py` / `spend.py` / `runway.py` / `validate.py` | The finance reports |
| `report.py` | Template rendering + writing under `outputs/` |
| `ingest.py` / `unlink.py` | Manual-statement ingest; remove a linked Item |

## Conventions

- **Amount sign (Plaid):** positive = money out (debit), negative = money in (credit). The
  store exposes `deposits()` / `outflows_between()` so callers don't re-derive it.
- **Secrets never leave the machine.** Tokens live only in `secrets/tokens.json`; raw
  transactions only in `data/store.db`. Both gitignored. Reports under `outputs/` carry no
  tokens and only masked account numbers.
- **Idempotent.** Every store write is an upsert; re-running a report overwrites its file.
