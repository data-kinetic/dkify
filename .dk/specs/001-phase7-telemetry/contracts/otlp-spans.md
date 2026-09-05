# Webhook Contract: OTLP span projection (`spans_from_run`)

> Formal contract for the derived OTLP trace of a run. **Documented vocabulary must
> match what the core ledger actually emits** (SC-013) — a projection built to a wrong
> doc produces root spans that *look* like they worked. `dk.gate` spans are projected
> from `Run.gates`, never from transcript events (FR-007).

## Purpose

The trace a telemetry sink receives for one run: a root span per run, one `dk.gate`
span per `GateResult`, attributes from a whitelist. Pure, deterministic, network-free,
derived at flush time — never persisted (the sender keeps no second copy to go stale).

## Trigger Events

| Event | When it fires | Source |
|-------|---------------|--------|
| `run_start` / `run_end` | run ledger record exists | core ledger (`src/dkify/ledger`) |
| `exception` / `timeout` | run outcome says so | core ledger |
| gate passed/failed | `Run.gates[*].exit_code` | **`Run.gates`, not transcript** |

The core ledger emits **only** `run_start | run_end | exception | timeout`. Neither the
core ledger nor the vendored distributor emits `tool_call` or `gate_end`; this contract
never claims them (they are absent from the documented mapping below).

## Delivery

- **Transport**: [future] OTLP/HTTP protobuf to `otlp.datakinetic.com/v1/*` — gated on
  dk-alchemy#1597; `telemetry.otlp.enabled` stays `false` until then (A-1).
- **Delivery guarantee**: at-least-once via the outbox backoff
  (`1m → 5m → 30m → 2h → 12h`, eight attempts, then `outbox/dead/`).
- **Ordering**: best-effort per run (one trace per run; no cross-run ordering promise).
- **Retry policy**: owned by the outbox, not the transport.
- **Timeout**: a hung endpoint must never delay a command beyond the flush spawn (SC-007).

## Span mapping (the corrected table)

| Span name | Kind | Derived from | Attributes (all whitelisted) |
|-----------|------|--------------|------------------------------|
| `dk.run` | ROOT | the `Run` record | `dk.run_id`, `dk.command`, `dk.kind`, `dk.outcome`, `dk.agent`, `dk.model_alias`, `dk.model_id`, `dk.feature`, `dk.task_id`, `dk.result_channel`, `dk.repo.remote_hash`, `gen_ai.usage.{input,output}_tokens`, `dk.cost.estimate_usd`, `dk.cost.actual_usd`, `dk.cost.stale`, `dk.files_touched.count` (a **count**, never paths), `dk.turns` |
| `dk.gate` | SPAN | `Run.gates[*]` (GateResult) | `dk.gate.name`, `dk.gate.command`, `dk.gate.exit_code`, `dk.gate.passed`, `dk.gate.elapsed_ms` |

No span attribute ever carries: a hostname, username, absolute path, transcript, diff,
file content, gate tail (`stdout_tail`/`stderr_tail`), `result` dict content, reviewer
text, or a credential. The repository is identified **only** by `dk.repo.remote_hash` —
sha256 of the git remote.

A run whose transcript is only `run_start` → `run_end` still yields one `dk.gate` span
per entry in `Run.gates` (fixture-tested, SC-005).

## Metrics (derived alongside, same whitelist)

`dk.run.duration` (seconds), `dk.tokens{kind}` (prompt/completion/thinking/total),
`dk.cost.usd{estimate,actual,stale}`, `dk.gate.result`, `dk.result_channel`.

## Security

- **Auth**: `telemetry.otlp` uses the OTLP HTTP Basic credential from
  `~/.dk/credentials.json` — the second store, never under `.dk/` (FR-015).
- **Egress gate**: `DK_TELEMETRY=0` suppresses the flush entirely (FR-012, SC-009).
- **Consent**: only sinks whose per-sink `enabled` key is truthy in the three-key gate
  are contacted (FR-011).

## Consumer Requirements

- The sink MUST accept the derived spans without the sender having to send anything
  beyond the whitelist (no enrichment from transcript).
- The sink MUST be reachable without the sender's command waiting on it — all egress is
  in the detached flush.

## Invariants

- Gate spans are a function of `Run.gates`, not of transcript events (FR-007).
- The documented event→span mapping matches the core ledger's actual vocabulary
  (SC-013).
- Span derivation is deterministic and network-free (NFR-001).

## Tags

`[PRIVY]`, `[DETCH]`, `[VERSN]`