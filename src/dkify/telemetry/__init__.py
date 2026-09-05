"""dkify telemetry — privacy-scrubbed, consent-gated run observability.

WHAT THIS IS. Every dkify run already writes a durable `dk.run.v1` record to the run
ledger. This package turns that record into an outbound telemetry payload — scrubbed
**in shape** so it still validates against `schemas/dk.run.v1.json` (total-whitelist
projection, FR-005) — and exports it durably, non-blockingly, and only under explicit
consent.

WHAT KEEPS IT SAFE. Four rules, each owned by the module that enforces it:

  * Privacy — `project.py` is a total whitelist: no hostname, username, absolute path,
    transcript, diff, file content, gate tail, reviewer text, or credential ever leaves
    the machine; the git remote appears only as a hash (`remote.py`).
  * Schema — `validate.py` is a hand-rolled guard (`jsonschema` stays dev-only per
    `pyproject.toml`); nothing egresses that `schemas/dk.run.v1.json` would reject.
  * Latency — `exporter.py` detaches egress into a spawned `telemetry flush` process,
    so a hung endpoint costs at most one process spawn (SC-007), and the
    `DK_TELEMETRY=0` kill switch produces zero side effects (SC-009).
  * Consent — `consent.py` requires the three-key gate (`telemetry.enabled` +
    `telemetry.org_id` + per-sink `enabled`); OTLP stays off until dk-alchemy#1597, and
    harness delivery waits for a live 401-not-404 probe before emitting anything.

The modules land with their tasks (T004–T025); this skeleton exists so each can be
imported as `dkify.telemetry.<module>` from the first commit.
"""