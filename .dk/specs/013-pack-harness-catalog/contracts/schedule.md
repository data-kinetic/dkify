# Contract: Schedules

A schedule is a trigger. It is not an executor.

---

## Storage

Project-local:

```
.dk/schedules/<schedule_id>.yaml
```

Example:

```yaml
schema: dk.schedule.v1
id: nightly-ci
pack: ci
command: ci.run
arguments: "--resume"
cron: "0 2 * * *"
timezone: America/Chicago
allow_agentic: false
enabled: true
```

Git-safe: no secrets. Arguments must not contain tokens.

---

## `GET /v1/schedules`

Lists schedule documents plus `next_due_at` and `last_run_id`.

Capability is off (`capabilities.schedules: false`) until this
endpoint exists. Clients must not assume cron is running.

---

## `POST /v1/schedules`

Body = the yaml fields as JSON.

| Error | When |
|---|---|
| `command_not_found` | unknown command |
| `schedule_agentic_refused` | `kind=agentic` and `allow_agentic` is not true |
| `command_not_namespaced` | pack/command mismatch |

If the command’s `schedule` addendum is `none`, reject even for
manual-looking cron (e.g. `ci.target`).

---

## `POST /v1/schedules/tick`

Called by `dkify schedule tick` from the operator’s crontab, or a
launchd plist. The server does not daemonize in v1.

For each enabled schedule with `next_due_at <= now`:

1. `POST /v1/runs` with `source=schedule`, `schedule_id`, same pack /
   command / arguments
2. Record `last_run_id`
3. Advance `next_due_at`

If the inner run returns 412, the schedule stays enabled and retries
next tick (consumee not ready is transient). If it returns 4xx other
than 412/409, disable the schedule and surface `doctor` — a bad
command will not tight-loop.

---

## Composition

Nightly intelligence → GTM facts is **two schedules**, not a DAG
engine:

```
02:00  ci.run --resume
03:00  ci.materialize
03:30  gtm.model && gtm.publish     # two schedules or one command
                                    # that the pack already chains
```

v1 does not grow a workflow product. If a pack needs a sequence, it
already has a verb (`ci.target`, `pitch.all`). Schedule that verb.

---

## Timezone

Default `America/Chicago` (operator rule). Stored on the document.
`tick` uses an explicit `now` in tests; never `datetime.now()`
without a tz.
