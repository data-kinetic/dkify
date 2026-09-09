# Telemetry

**Off by default, and not shippable end-to-end until the OTLP tenancy partition
lands.** This documents the design and says plainly why it is not switched on.

Local query (remaining work, status, errors) is the sqlite store at
`.dk/dkify.sqlite` — see [store.md](store.md). OTLP export is a later whitelist
projection of the same `Run` records and stays off until dk-alchemy#1597.

## Using it

`dkify telemetry` is the whole surface: `preview` and `status` work **before** anything
is enabled (offline, local-only reads), `enable` is the typed-consent gate, `flush` is
the delivery loop, and `audit` is the determinism check behind the append-only journal.

```bash
dkify telemetry status               # why everything is off — consent + #1597
dkify telemetry preview <run_id>     # the exact outbound payload, offline, pre-consent
dkify telemetry enable               # renders a real run, requires the org id typed back
dkify telemetry flush [--quiet]      # deliver every due outbox item now
dkify telemetry audit <run_id>       # re-render must equal what sent.jsonl recorded
```

A worked preview → enable → audit walkthrough lives in the
[phase-7 quickstart](../../.dk/specs/001-phase7-telemetry/quickstart.md), and the five
commands are in the [command reference](../user-guide/commands.md).

## Why it is not on

`otlp.datakinetic.com` is the only internet-facing ingest path in the cluster, and the
edge route's own comments describe the problem:

> Loki has `auth_enabled false`, Mimir has `multitenancy_enabled false`, and Tempo has no
> auth block at all. The backends accept whatever they are handed. Everything protecting
> them is at this edge.

That edge is **one shared basic-auth credential**. So every install shipping telemetry
would write into one un-partitioned tenant, through a credential everyone shares.

dkify runs on client work. That is not a thing to hand to an external user.

Tracked as **data-kinetic/dk-alchemy#1597**. Until it lands, `telemetry.otlp.enabled`
stays `false` and `doctor` says why — the exporter architecture is
partition-independent, so what does not need the partition (the projection, validation
and span derivation) is pure, offline, and ships regardless.

## What it would send

A **projection of records that already exist** — the run ledger under `.dk/runs/` — not
new instrumentation. The exporter is a pure function of files already on disk, so an
offline run is recoverable later and the executor's hot path is untouched.

The core ledger emits exactly four events — `run_start | run_end | exception | timeout` —
and spans are derived from the run record, never from a transcript event log:

| Event | Span | Derived from |
|-------|------|--------------|
| `run_start` / `run_end` | `dk.run` (root) | the run ledger record |
| `exception` / `timeout` | `dk.run` | the record's `outcome`, not a transcript event |
| gate passed / failed | `dk.gate` | `Run.gates[*]` — one span per gate result |

| Span | Kind | Attributes (all whitelisted) |
|------|------|------------------------------|
| `dk.run` | ROOT | `dk.run_id`, `dk.command`, `dk.kind`, `dk.outcome`, `dk.agent`, `dk.model_alias`, `dk.model_id`, `dk.feature`, `dk.task_id`, `dk.result_channel`, `dk.repo.remote_hash`, `gen_ai.usage.{input,output}_tokens`, `dk.cost.estimate_usd`, `dk.cost.actual_usd`, `dk.cost.stale`, `dk.files_touched.count` (a **count**, never paths), `dk.turns` |
| `dk.gate` | SPAN | `dk.gate.name`, `dk.gate.command`, `dk.gate.exit_code`, `dk.gate.passed`, `dk.gate.elapsed_ms` |

The ledger's event vocabulary is exactly those four events — no other event names are
projected into spans. Gate spans come from the run's own gate results, so a run whose
transcript is only `run_start` → `run_end` still yields every `dk.gate` span.

Metrics: `dk.run.duration`, `dk.tokens{kind}`, `dk.cost.usd{estimate,actual,stale}`,
`dk.gate.result`, `dk.result_channel`.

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

`.dk/telemetry/sent.jsonl` records `{ts, kind, run_id, payload_sha256, bytes, endpoint,
http_status}` per export — append-only, never rewritten. `dkify telemetry audit <run_id>`
re-renders what was sent from the deterministic projection and compares it against the
recorded sha — there is no second copy to go stale.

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
| projection core (scrub → validate → spans) | **shipped** with this feature — pure, offline, consent-gate independent |
| exporter | part of this feature — outbox + detached flush, **off by default** |
| OTLP egress | **off** — `telemetry.otlp.enabled: false` until dk-alchemy#1597 lands |
| harness events | **off** — merge-gated on a live 401-not-404 probe of the harness-runs route |
| blocker | dk-alchemy#1597 (one shared OTLP tenant) |
