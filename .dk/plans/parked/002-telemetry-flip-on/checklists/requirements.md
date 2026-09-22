# Requirements Checklist — 002-telemetry-flip-on

> Pre-merge verification checklist. Every functional requirement must be verified
> before the feature is complete. Checkboxes are ticked as gates pass during
> implementation; the `Verify` column names the test/probe that proves it.

## Traceability

| ID | Requirement (short) | User Story | Verified |
|---|---|---|---|
| FR-001 | Harness delivery activates only on a live 401-not-404 probe; probe result recorded | US-1, US-5 | [ ] |
| FR-002 | Activated harness events deliver on the retry path and land in the sent journal with payload hash | US-1 | [ ] |
| FR-003 | "Already delivered" sink response counts as delivered; no duplicate sink record | US-1 | [ ] |
| FR-004 | Route regression to 404 resumes deferral without error or data loss | US-1, US-5 | [ ] |
| FR-005 | OTLP default flips to enabled only after per-org tenancy + per-org-safe credentials | US-2, US-5 | [ ] |
| FR-006 | Migration preserves consent and per-project export state — no loss, no dupes, no unsolicited exports | US-2 | [ ] |
| FR-007 | Three-key consent gate preserved: no export without consent + org id | US-2, US-5 | [ ] |
| FR-008 | Live acceptance reports the external blocker when credentials are absent — never passes or silently skips | US-3 | [ ] |
| FR-009 | Acceptance trace visible under exactly the target tenant (isolation proven) | US-3 | [ ] |
| FR-010 | Close-out: no "gated on" caveats in docs/contract/doctor; decision recorded; tracking issue closed | US-4 | [ ] |
| FR-011 | Each flip-on step names owner repo, issue, live-verified state | US-1, US-2, US-3, US-5 | [ ] |

## Verification Gates

Flip-on (dkify#42):

- [ ] `events.py` merges only after the harness-runs probe shows **401, not 404** (three consecutive checks) — SC-001
- [ ] pending harness events for a real run appear in `sent.jsonl` within one retry cycle after the gate passes — SC-001
- [ ] route regression probe (401 → 404) leaves events deferred, no crash, no loss — FR-004
- [ ] idempotency: a 409/"already delivered" response is recorded as delivered; no duplicate sink record — FR-003
- [ ] `telemetry.otlp.enabled` default flips to `true` only when tenancy + per-org-safe credentials exist — FR-005
- [ ] upgrade of an existing enabled project preserves consent + export state; zero lost, zero duplicated — SC-002
- [ ] a project with consent but no org id is blocked at enable time, not silently exported — FR-007
- [ ] `DK_TELEMETRY=0` still suppresses everything post-flip (carried from phase 7) — FR-007

Live acceptance:

- [ ] real `~/.dk/credentials.json` (or token + org id) for a known org — SC-003 prerequisite
- [ ] `dkify auth login` health check passes (200) — SC-003 prerequisite
- [ ] real local run's trace visible in Grafana under the target tenant and NO other — SC-003
- [ ] second tenant cannot see the acceptance trace — SC-003, FR-009
- [ ] no credentials obtainable → step reports the named blocker (monorepo#65), no pass, no silent skip — FR-008

Close-out:

- [ ] no "gated on #1597" / equivalent caveat in `docs/telemetry.md`, `contracts/otlp-spans.md`, doctor `DK045`
- [ ] decision record saved (flip-on + rationale)
- [ ] dkify#13 closed; dkify#42 closed

Safety invariant (all stages):

- [ ] zero egress asserted with route 404 — SC-004
- [ ] zero egress asserted with no tenancy — SC-004
- [ ] zero egress asserted with no credentials — SC-004

## Environment Prerequisites (not satisfiable in an unauthenticated review)

- [ ] `POST /orgs/:orgId/harness/runs` returns **401, not 404** (monorepo#69) before harness wiring
- [ ] per-org ingest tenancy at the OTLP edge (dk-alchemy#1705), reconciled vs D-MT-01, before the default flip
- [ ] obtainable credentials — Clerk profile + `otlp` namespace (blocked on monorepo#65 today) — before live acceptance
- [ ] live probe `api.datakinetic.com/health` → 200

## Acceptance Criteria (from the source brief, `docs/telemetry-rollout-coordination.md`)

- [ ] Harness delivery wired once the route answers 401 (dkify#42 item 1)
- [ ] OTLP consent flipped on under per-org-safe tenancy, with migration (dkify#42 item 2)
- [ ] Live acceptance: real trace, right tenant, no other (dkify#42 item 3)
- [ ] Close-out: doctor `DK045`, docs/contract caveats dropped, decision recorded, dkify#13 closed (dkify#42 item 4)