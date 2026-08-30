# Telemetry

**Off by default, and currently not shippable.** This documents the design and says
plainly why it is not switched on.

## Why it is not on

`otlp.datakinetic.com` is the only internet-facing ingest path in the cluster, and the
edge route's own comments describe the problem:

> Loki has `auth_enabled false`, Mimir has `multitenancy_enabled false`, and Tempo has no
> auth block at all. The backends accept whatever they are handed. Everything protecting
> them is at this edge.

That edge is **one shared basic-auth credential**. So every install shipping telemetry
would write into one un-partitioned tenant, through a credential everyone shares.

dkify runs on client work. That is not a thing to hand to an external user.

Tracked as **data-kinetic/dk-alchemy#1597**. Until it lands there is no exporter to
switch on: `src/dkify/telemetry/` does not exist. When it does, `telemetry.otlp.enabled`
defaults to `false` and `doctor` will say why.

Picking this up? Read **[handover-phase-7.md](handover-phase-7.md)** first — it records
what is actually on disk versus what this document describes, and two findings that change
the plan.

## What it would send

A **projection of records that already exist** — the run ledger under `.dk/runs/` — not
new instrumentation. The exporter is a pure function of files already on disk, so an
offline run is recoverable later and the executor's hot path is untouched.

```
dk.pipeline                 dk.command, dk.feature, dk.project, dk.agent
├─ dk.stage                 specify | clarify | plan | tasks | analyze | implement
│  └─ dk.task               dk.task.id, dk.task.kind
│     ├─ dk.model           gen_ai.system, gen_ai.usage.{input,output}_tokens
│     ├─ dk.tool  ├─ dk.gate  ├─ dk.review  └─ dk.commit
└─ dk.worktree / dk.merge   swarm waves
```

Metrics: `dk.run.duration`, `dk.tokens{kind}`, `dk.cost.usd{stale}`, `dk.gate.result`,
`dk.review.score`, `dk.task.attempts`, `dk.context.tokens`.

## What it would never send

Not by policy — by construction. The payload is a **total whitelist projection**, never a
passthrough dict, so adding a field to the ledger cannot leak it:

- no transcripts, prompts or diffs
- no file contents
- **no file paths** — counts only
- no gate stdout/stderr tails
- no reviewer blocker text
- no hostname, username, or absolute path

The repository is identified by `dk.repo.remote_hash` — a sha256 of the git remote, which
distinguishes repositories without naming a client.

## Transport

Verified against the cluster, not assumed:

| | |
|---|---|
| endpoint | `otlp.datakinetic.com/v1/*` |
| protocol | OTLP/HTTP **protobuf** — gRPC is deliberately not exposed |
| auth | HTTP **Basic** (`otlp-basic-auth`, htpasswd from Doppler) — *not* the Clerk bearer |
| limits | 50 req/s, 4 MiB body |

Two different credentials, so the config models both. Durable domain events go to Carbon
as a `HarnessRun` record with the Clerk bearer; spans and metrics go to OTLP with basic
auth.

## Consent

Three keys, **all** required, plus a kill switch:

```yaml
telemetry:
  enabled: false
  org_id: null
  otlp:   {enabled: false, endpoint: https://otlp.datakinetic.com}
  events: {enabled: false, endpoint: https://api.datakinetic.com}
```

`DK_TELEMETRY=0` always beats config.

`dkify telemetry enable` renders **the exact payload from a real local run** and requires
typed confirmation. It refuses if `org_id` is unset, so nothing is ever attributed to the
wrong tenant by accident.

## Auditing

`.dk/telemetry/sent.jsonl` records `{ts, kind, run_id, bytes, endpoint, http_status}` per
export. `dkify telemetry audit --run <id>` re-renders what was sent from the deterministic
projection — there is no second copy to go stale.

`dkify telemetry preview <run_id>` works **before** enabling anything.

## Never in-process

The exporter runs detached at command end and writes to an outbox with backoff
(1m → 5m → 30m → 2h → 12h, eight attempts, then `outbox/dead/`). A hung endpoint cannot
hang a command. That is a hard rule, not a target.

## Status

| | |
|---|---|
| design | complete |
| run ledger it projects from | **shipped** — `.dk/runs/`, since phase 2 |
| exporter | not written |
| blocker | dk-alchemy#1597 |
