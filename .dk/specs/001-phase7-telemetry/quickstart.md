# Quickstart — phase7-telemetry

> How a developer new to this feature gets from a fresh clone to a working setup.

## Prerequisites

- Python ≥ 3.11 (CI matrix: 3.11 / 3.13 / 3.14; this repo dogfoods 3.12)
- `uv` or a venv of your own; `git`

## 1. Install

```bash
cd dkify
uv venv .venv --python 3.12
uv pip install -e ".[dev]"     # dev extra adds pytest + jsonschema (test-only)
```

## 2. Verify the baseline

```bash
python -m pytest -q            # expect: ~1390 passed, 11 skipped
```

The one known local failure (`test_agent_runtime.py::test_a_missing_binary…`) is an
environment artifact of a fake binary path on macOS Python 3.12 — unrelated to this
feature (CI is green).

## 3. What the feature adds

| Command / module | Purpose |
|------------------|---------|
| `src/dkify/telemetry/project.py` | Pure payload projection (`scrub_run`) + whitelist |
| `src/dkify/telemetry/spans.py` | Pure span projection (`spans_from_run`) |
| `src/dkify/telemetry/outbox.py` | Outbox dir, meta sidecar, backoff schedule, dead-letter |
| `src/dkify/telemetry/exporter.py` | Export hook: validate → outbox → detached flush spawn |
| `src/dkify/telemetry/journal.py` | `sent.jsonl` append-only audit + audit re-render |
| `src/dkify/telemetry/consent.py` | Three-key gate, `DK_TELEMETRY=0` kill switch, config defaults |
| `src/dkify/telemetry/events.py` | Carbon `HarnessRun` delivery (probe-gated, unwired until 401) |
| `src/dkify/telemetry/cli.py` | `dkify telemetry enable \| preview \| audit \| flush \| status` |
| `upgrade --adopt` fix | Seed minimal config + manifest for a `.dk/` without `config.yaml` |
| `init --force` backup | List + back up non-scaffold files before overwriting |

## 4. Local exercise (no network, no consent)

```bash
# A run must exist in the ledger first — any dkify command that records one.
dkify telemetry preview <run_id>     # renders the exact outbound payload, offline
dkify telemetry status               # explains why everything is off (consent + #1597)
```

Preview and status work **before telemetry is enabled in any way** (FR-008).
`DK_TELEMETRY=0` guarantees zero side effects — nothing is written, nothing spawned.

## 5. Enabling (explicit consent)

1. Set the org: `dkify auth login` (writes `~/.dk/credentials.json`, outside the repo).
2. `dkify telemetry enable` — renders the exact payload from a real local run, requires
   typed confirmation; **refuses if `org_id` is unset**; writes the three keys into
   `.dk/config.yaml`.
3. Confirm the state and the doctor check: `dkify doctor` (look for the telemetry
   finding — it states plainly why OTLP stays off while dk-alchemy#1597 is open).

## 6. Auditing

```bash
dkify telemetry audit <run_id>       # re-renders what was sent; matches sent.jsonl
less .dk/telemetry/sent.jsonl        # the append-only record of what left the machine
```

## Troubleshooting

- **"telemetry.otlp.enabled is false"** — expected until dk-alchemy#1597 lands
  (tenancy partition). See `docs/telemetry.md` and the doctor finding.
- **Harness events never emit** — expected until `POST /orgs/:orgId/harness/runs`
  returns 401 (live), not 404. See `contracts/harness-runs-api.md` probe gate.
- **Upgrade on a pre-manifest repo** — `dkify upgrade --adopt` seeds the manifest and
  writes nothing else; `dkify upgrade` then applies normally. If it exits non-zero it
  names the files it saw and the next command.