# Requirements Checklist — 001-phase7-telemetry

> Pre-merge verification checklist. Every functional requirement must be verified
> before the feature is complete. Checkboxes are ticked as gates pass during
> implementation; the `Verify` column names the test/probe that proves it.

## Traceability

| ID | Requirement (short) | User Story | Verified |
|---|---|---|---|
| FR-001 | `upgrade --adopt` handles `.dk/` without `config.yaml` (seed minimal, or diagnose files + next command) | US-1 | [ ] |
| FR-002 | `init --force` over foreign `.dk/`: list, back up, print before writing | US-2 | [ ] |
| FR-003 | `doctor` never suggests `--adopt` without `config.yaml`; distinguishes pre-manifest / non-project | US-3 | [ ] |
| FR-004 | Restore path operates on existing files only, never aborts on absent ones | US-1 | [ ] |
| FR-005 | Payload whitelist: no path/credential/hostname/transcript/diff/content/gate tail/reviewer text; remote as hash | US-4 | [ ] |
| FR-006 | `result_channel: none|sentinel` runs project cleanly (no crash, no skip) | US-9 | [ ] |
| FR-007 | `dk.gate` spans from `Run.gates`, not transcript; run_start-only run still yields gate spans | US-8 | [ ] |
| FR-008 | `telemetry preview <run_id>` works offline, pre-enable, exact payload | US-5 | [ ] |
| FR-009 | Outbox + backoff 1m→5m→30m→2h→12h, 8 attempts, dead-letter + 1 log line; schema validation before egress | US-6 | [ ] |
| FR-010 | Detached flush; hung endpoint delays command by ≤ spawn | US-6 | [ ] |
| FR-011 | Consent: 3 keys required; typed confirmation; refuses without `org_id` | US-7 | [ ] |
| FR-012 | `DK_TELEMETRY=0` suppresses everything incl. detached flush | US-7 | [ ] |
| FR-013 | `telemetry:` config default; doctor explains `otlp.enabled: false` while #1597 open | US-7 | [ ] |
| FR-014 | `telemetry audit <run_id>` deterministic re-render vs `sent.jsonl` | US-10 | [ ] |
| FR-015 | Credentials in existing store, never in `.dk/` | US-7 | [ ] |
| FR-016 | Goose integration instructs agent to write `dk.result.v1` | US-9 | [ ] |
| FR-017 | Harness delivery gated on live 401-not-404 probe of `POST /orgs/:orgId/harness/runs` | US-6 | [ ] |

## Verification Gates (from plan §6, dkify side)

Phase 7:
- [ ] `dkify telemetry preview <run_id>` renders the exact payload, offline, no network
- [ ] whitelist test passes against a real run record containing a client path and a credential-shaped string
- [ ] whitelist test also passes for a run with `result_channel: "none"`/`"sentinel"` — projects cleanly, no crash, no skip
- [ ] `dk-gate` spans projected from `Run.gates`, not transcript — a `run_start`-only run still yields gate spans
- [ ] `DK_TELEMETRY=0` suppresses everything, including the detached flush
- [ ] a hung endpoint does not delay a command by more than the spawn (asserted test)
- [ ] payload validates against `schemas/dk.run.v1.json` before it leaves the machine
- [ ] span-mapping doc matches core-ledger vocabulary (`run_start | run_end | exception | timeout`; no `tool_call`/`gate_end`)
- [ ] `telemetry audit <run_id>` matches `sent.jsonl`
- [ ] `events.py` merges only after `/docs-json`/probe shows harness-runs route as 401, not 404

dkify#26:
- [ ] `upgrade --adopt` adopts (or names files + next command) on a `.dk/` with no `config.yaml`
- [ ] `init --force` over a foreign `.dk/` lists and backs up non-scaffold files before writing
- [ ] `doctor` does not recommend `--adopt` unless `config.yaml` is present
- [ ] rocksteady-shaped repo reaches current scaffold with no hand-copied backup and no failed `git checkout AGENTS.md`

## Environment Prerequisites (not satisfiable in an unauthenticated review)

- [ ] A live `~/.dk/credentials.json` or `DK_API_TOKEN` + `DK_ORG_ID` for a real org
- [ ] `dkify auth login` health check passes against `api.datakinetic.com` (200)
- [ ] `POST /orgs/:orgId/harness/runs` returns **401, not 404** from `/docs-json`/probe before `events.py` ships
- [ ] Post-#1597: a trace from a real local run appears in Grafana under the right tenant and no other

## Acceptance Criteria (from issue dkify#26, US-1)

- [ ] The `no-hype-ai/rocksteady` shape (docs-only `.dk/`, `CLAUDE.md` at root, `AGENTS.md` only under `workspace/`) can be brought onto the current scaffold without a hand-copied backup and without a failed `git checkout AGENTS.md`.