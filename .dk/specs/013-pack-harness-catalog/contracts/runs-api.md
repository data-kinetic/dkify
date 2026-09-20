# Contract: Runs API

**Schema:** `dk.pack.run.v1`  
**Does not replace:** `dk.execution.v1` (pipeline worker) or Carbon ingest  
**Executes:** `python -m <runtime.package> <verb> <arguments…>`

---

## `POST /v1/runs`

Start one pack command.

**Headers:**

| Header | Required | Notes |
|---|---|---|
| `Content-Type` | yes | `application/json` |
| `Idempotency-Key` | no | If present, replay of the same body returns the original run (200) |

**Body:**

```json
{
  "schema": "dk.pack.run.v1",
  "pack": "ci",
  "command": "ci.run",
  "arguments": "all",
  "resume": null,
  "parent_run_id": null,
  "source": "api",
  "agent": null,
  "timeout_s": 1800,
  "budget_usd": null
}
```

| Field | Required | Rules |
|---|---|---|
| `schema` | yes | `dk.pack.run.v1` |
| `pack` | yes | slug |
| `command` | yes | must start with `<pack>.` |
| `arguments` | no | string passed after the verb |
| `resume` | no | opaque session token; also accepted as `--resume` in arguments |
| `parent_run_id` | no | previous run |
| `source` | no | `api` `skill` `schedule` `cli`; default `api` |
| `schedule_id` | no | required when `source=schedule` |
| `agent` | no | only honored when command `kind=agentic`; otherwise ignored |
| `timeout_s` | no | default 1800 |
| `budget_usd` | no | advisory except where the agent runtime can enforce it |
| `mcp` | — | **ignored**; named in `ignored_fields` |
| `env` | — | **ignored**; named in `ignored_fields` |
| `tools` | — | **ignored** (UHP reserved-field lesson) |

**Response 201:**

```json
{
  "schema": "dk.pack.run.v1",
  "run_id": "2026-09-14T07-10-00Z-ci-run-ab12cd",
  "pack": "ci",
  "command": "ci.run",
  "arguments": "all",
  "status": "queued",
  "outcome": null,
  "parent_run_id": null,
  "source": "api",
  "ignored_fields": [],
  "created_at": "2026-09-14T07:10:00-05:00"
}
```

**Errors:**

| HTTP | Code |
|---|---|
| 400 | `command_not_namespaced`, schema/body invalid |
| 404 | `pack_not_found`, `command_not_found` |
| 409 | `pack_not_installed`, `pack_not_runnable` |
| 412 | `consumes_missing`, `read_model_unready`, `requires_unsatisfied` |
| 409 | Idempotency replay with **different** body |

412 is used for preconditions so a scheduler can distinguish “not yet”
from “does not exist.”

---

## `GET /v1/runs/{run_id}`

**Query:** `after=<event seq>` (default 0)

**Response 200:**

```json
{
  "schema": "dk.pack.run.v1",
  "run_id": "2026-09-14T07-10-00Z-ci-run-ab12cd",
  "pack": "ci",
  "command": "ci.run",
  "status": "running",
  "outcome": null,
  "events": [
    {
      "schema": "dk.execution.event.v1",
      "seq": 1,
      "eventType": "run_start",
      "timestamp": "2026-09-14T07:10:01-05:00",
      "payload": { "argv": ["python", "-m", "ci", "run", "all"] }
    }
  ],
  "result": null
}
```

When `status=finished`, `result` is present unless `after` still has
unconsumed events (same cursor rule as `execution/server.py`).

`result` includes ledger projection: `outcome`, `artifacts`,
`tokens`, `cost_*`, `error` (scrubbed).

404 → `run_not_found`.

---

## `POST /v1/runs/{run_id}/cancel`

Signals the process group (existing execution-store behavior).

| HTTP | Meaning |
|---|---|
| 200 | cancel recorded; outcome `cancelled` or already finished |
| 404 | `run_not_found` |
| 409 | `run_not_cancellable` only if the server can prove the process is gone **and** the row is already terminal — prefer 200 idempotent cancel |

Cancellation is not reported as `failed`.

---

## `GET /v1/runs/{run_id}/artifacts`

```json
{
  "run_id": "…",
  "artifacts": [
    {
      "path": ".dk/packs/ci/outputs/decks/T123.html",
      "sha256": "…",
      "byte_length": 84211
    }
  ]
}
```

**Must not list:** `.env`, `.env.local`, `~/.dk/credentials.json`,
token files, `data/` objects the pack marks secret.

Paths are project-relative. No `file://` URLs (Carbon ingest already
rejects raw URLs; keep that discipline).

---

## Subprocess contract

Working directory: project root.

argv:

```
<project>/.dk/.venv/bin/python -m <runtime.package> <verb> <arguments split>
```

If `arguments` is a single string, it is split with
`shlex.split` (POSIX). Do not pass the whole string as one argv
element unless the command’s addendum later says so.

Environment:

- inherit the process env (operator-set secrets stay available)
- do **not** merge request-body `env`
- do **not** interpolate tokens into argv (see `harnesses.py` lesson:
  tokens in `ps` are visible)

Stdout/stderr: captured into the run transcript (local). Not returned
in full on the HTTP result. A short `error` field (≤ 2000 chars) on
failure, matching ledger practice.

---

## Relationship to `dk.execution.v1`

| | Pack runs | ARC execution worker |
|---|---|---|
| Schema | `dk.pack.run.v1` | `dk.execution.v1` |
| Commands | `<slug>.<verb>` | `dk.specify`…`dk.implement` |
| Checkout | current project | ephemeral git checkout |
| Class | n/a | `internal`/`system` only |
| Store | may share sqlite or ledger dir | `executions.sqlite3` |

v1 may implement pack runs **without** going through the ARC worker.
Sharing the event-cursor and cancel implementation is encouraged;
sharing the command allow-list is not.

If an implementer widens `COMMANDS` in `execution/contract.py`, that
must be a listed allow-list of installed pack verbs, not `str` open
season.

---

## Telemetry

On finish, if telemetry consent is on, the **existing**
`scrub_run` projection is exported to Carbon ingest. Pack runs do not
get a second payload shape. `command` will be `ci.run` etc.; scorecards
already group by `taskKind=command`.
