# Handoff to dk-alchemy — unblock dkify#42/#13 (telemetry flip-on)

**From**: dkify (data-kinetic/dkify) — the drive repo, verified live 2026-09-09
**To**: dk-alchemy (data-kinetic/dk-alchemy) — platform/infra + the OTLP + harness-runs receivers
**Goal**: close dkify#42 (telemetry flip-on) and its umbrella dkify#13. dkify-side is DONE except the two decisions below; the remaining work is yours to action and hand back.

---

## 1. Context — what is already verified live (do not re-litigate)

dkify's telemetry is a three-key consent gate (FR-011): `telemetry.enabled` + `telemetry.org_id` + per-sink `enabled`. The harness-runs **events** sink is fully consented and armed; the **otlp/trace** sink is off pending your decisions. Verified on the drive repo today:

- `dkify auth status` → `ok` — profile credential for `org_36l9oJ4UmMJNa2HRVgGJBRCNlev` at `https://api.datakinetic.com`; `~/.dk/credentials.json` present, mode 0600 (**G3 closed** — monorepo#65).
- FR-017 probe: `POST https://api.datakinetic.com/orgs/org_36l9oJ4UmMJNa2HRVgGJBRCNlev/harness/runs` with `Authorization: Bearer dkify-probe`, body `{}` → **401** — the route exists behind Clerk auth (**G1 closed** — monorepo#69).
- `dkify telemetry enable` ran: `.dk/config.yaml` now has `enabled: true`, `org_id: org_36l9oJ4UmMJNa2HRVgGJBRCNlev`, `events.enabled: true`. `telemetry status` → effective on, events on.
- Ledger has scrub+validate-clean runs; delivery signs the real profile bearer; `Idempotency-Key: run_id` is set per contract.

Your G2 chain is **dk-alchemy#1597** (shared-tenant observation) → **#1705** (per-org tenancy work, explicitly "unblocks dkify#42/#13") → **#1737** (reconciliation vs **D-MT-01 / PR #1706**, merged: **the trace half is available now** — span `org` → per-tenant Tempo via the passthrough; only the FR-005 flip decision remains).

---

## 2. Exactly what dkify sends — the wire contracts to match against

### 2a. Events sink (`harness-events`) — live contract, already running
- **Route**: `POST {api_base}/orgs/{org_id}/harness/runs`
- **Headers**: `Content-Type: application/json` · `Authorization: Bearer <profile token>` · `Idempotency-Key: <run_id>` (a 409 means already-stored and is treated as delivered; 4xx → dead-letter; 5xx → backoff; network error → retry on the outbox schedule)
- **Body**: the canonical scrubbed `dk.run.v1` record (schema `dk.run.v1`: run_id, command, kind, parent_run_id, agent, model_alias/model_id, feature, task_id, started_at/ended_at, outcome, result_channel, tokens, turns, cost_*, commit_sha, files_touched, gates, result, worktree, error)
- **Probe gate**: POST with `Authorization: Bearer dkify-probe`, body `{}`; 401 → route exists (flip); 404 → absent (sealed). Currently flipped.

### 2b. Trace sink (`otlp-send`) — the sink your decisions unlock
- **Route**: `POST {telemetry.otlp.endpoint}` (configured as `https://otlp.datakinetic.com`; dkify POSTs the endpoint verbatim with no path suffix — confirm the exact path you want, e.g. `/v1/traces`)
- **Headers**: `Content-Type: application/json` · `Authorization: Basic base64(<username>:<password>)` from the `telemetry.otlp` namespace of `~/.dk/credentials.json` (FR-015/D007; **no env channel**, by design)
- **Body**: a JSON array of span records `[ {kind, name, trace_id, span_id, parent_span_id, started_at, ended_at, status, attributes, resource} ]` — OTLP-flavoured but **not** the protobuf OTLP; dkify posts raw JSON and expects a JSON-tolerant receiver. Confirm whether you want protobuf/OTLP-HTTP envelopes instead — **this is a decision you must make** (see D2).

### 2c. ⚠️ The tenant gap you must close before traces are usable
D-MT-01 says "the moment a sender sets `org` on spans, per-tenant trace isolation is live." **dkify does not currently send `org` on spans.** The root-span attribute whitelist (`telemetry/spans.py`) contains only: `dk.run_id, dk.command, dk.kind, dk.outcome, dk.agent, dk.model_alias, dk.model_id, dk.feature, dk.task_id, dk.result_channel, dk.repo.remote_hash, gen_ai.usage.input_tokens, gen_ai.usage.output_tokens, dk.cost.estimate_usd, dk.cost.actual_usd, dk.cost.stale, dk.files_touched.count, dk.turns`. There is **no org/tenant attribute anywhere**. per-tenant trace isolation cannot work until you specify HOW dkify names the tenant (see D2-2).

---

## 3. The decisions dkify needs from you (this is the "action your side")

### D1 — FR-005 flip decision (the #1737 Ask)
Re-scope **dk-alchemy#1737** per its own Ask and land the decision, with a **live-verified** statement dkify's decision D013 can consume:

1. Confirm the **trace half** of #1705's three acceptance boxes is now met by D-MT-01's passthrough + span `org` — or name precisely what is still missing.
2. Confirm whether **FR-005 credential safety still requires the 054 `tenancy_tier`/`isolated` enablement** before dkify flips `otlp.enabled`, or whether **trace-only sufficiency** is your ruling. This is the single most load-bearing answer: it decides whether dkify flips now or waits on 054.
3. Post that state to #1737 so the dkify#42 flip decision is made against facts, not intent.

### D2 — the OTLP contract dkify should configure (so dkify's one wire change is right first time)
1. **Endpoint + path**: the exact URL dkify's `telemetry.otlp.endpoint` should carry (including path suffix), so processing is JSON/OTLP-compatible.
2. **Tenant on spans**: the attribute name dkify must add to its root-span whitelist for D-MT-01 isolation — i.e. is it `org`, `tenant_id`, `dk.org_id`, or something else? Once you name it, dkify adds exactly that attribute (populated from `telemetry.org_id`) to the whitelist. If instead you want tenant by **credential/header only** (not on the span), say so and confirm the Basic-auth pair is per-org.
3. **Credential provisioning path**: how dkify obtains its OTLP Basic pair (`telemetry.otlp` namespace) — per-org tuple you mint, or a shared pair your receiver maps to the org (the #1597 story). If the latter, confirm the shared pair is acceptable for the FR-005 decision in D1-2.
4. **Acceptance fixture**: one curl/command dk-alchemy can run to prove the receiver ingests a dkify-shaped payload (span JSON array with a real `org` attribute) and that it lands queryable in Tempo.

### D3 — harness-events receiver confirmation
The route answers 401, but dkify needs to know the **downstream is real**: confirm that `POST /orgs/:orgId/harness/runs` with a valid bearer **ingests, stores, and is queryable**, and that **409 semantics** (`Idempotency-Key` duplicate) hold as the contract says. Post a verification note on the route's owning issue (monorepo#69 or the harness-runs contract issue) — one line from you unblocks dkify fully on the events half.

---

## 4. Definition of done — what dkify needs back to close #42/#13

- [ ] **#1737** re-scoped per its Ask with the **D1** ruling (trace-only sufficient vs 054 required) + live-verified state posted.
- [ ] **D2** answered in full: endpoint/path, span tenant attribute name (or "credential-keyed, no span attr"), credential provisioning path, acceptance fixture.
- [ ] **D3** posted: harness-runs downstream verified (ingest → store → queryable; 409 dedupe confirmed).
- [ ] (Conditional on D1) **054 tenancy-tiers / `isolated`** landed OR explicitly deferred with the FR-005 ruling in #1737.

**After you hand these back**, dkify-side work is small and known: add the named tenant attribute to the span whitelist, set `telemetry.otlp.endpoint`/credential per your contract, and flip `telemetry.otlp.enabled`. Then a live trace from the drive repo lands in Tempo per your acceptance fixture, which is the cross-repo acceptance that closes #42 → #13.

**Out of scope / do not touch**: dkify#28/T013 (authenticated *staging* run dispatch — carbon-side, separate). Events delivery is already live and needs nothing from you except D3's confirmation.

---

## 5. Suggested dk-alchemy work order

1. **D1** — read the three issues + D-MT-01 decision record; post the FR-005 ruling on #1737 (fastest, unblocks everything).
2. **D3** — verify the harness-runs downstream + 409; post the note (one command).
3. **D2** — pin the OTLP contract; provide the acceptance fixture; mint/provision the Basic pair per your ruling.
4. **054** — only if D1 says it gates the flip; otherwise defer explicitly.

Each of the four hand-backs is a comment on the owning issue (plus whatever code/migration 054 needs). dkify will consume them, make its one wire change, and run the cross-repo acceptance.

---

*Prepared by the dkify drive repo — verified wire contracts above are from `src/dkify/telemetry/{flush,events,spans,exporter}.py` and `src/dkify/auth.py` at `e45f9d7`.*