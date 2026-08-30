# Handover — Phase 7 (telemetry), and the dk-alchemy work that unblocks it

**Audience:** the next agent or engineer picking this up, in `data-kinetic/dk-alchemy`
first and `data-kinetic/dkify` second.

**Written:** 2026-08-30, at the point where phases 0–6 and 8 are merged and phase 7 is the
only thing left.

Everything below is either something I verified against the tree, or is explicitly marked
as **unverified**. Two findings contradict the plan of record; they are in
[§3](#3-two-findings-that-change-the-plan) and you should read them before writing any
YAML.

---

## 1. Where things stand

| | |
|---|---|
| `data-kinetic/dkify` | v1.0 phases 0–6 and 8 merged. Phase 7 is **not started** — there is no `src/dkify/telemetry/` package at all. |
| `data-kinetic/dk-alchemy` | **#1597** open, no work started. This is the blocker. |
| `data-kinetic/data-kinetic-carbon-monorepo` | Mesh models and routes shipped (#28). `HarnessRun` — the telemetry-side model — is **not** in `schema.prisma`. |

The design is written and stable: **[`docs/telemetry.md`](telemetry.md)**. This document
does not restate it. Read that first; this is the delta between it and reality, plus the
order of operations.

### Why it is blocked, in one paragraph

`otlp.datakinetic.com` is the only internet-facing ingest path in the cluster. Loki has
`auth_enabled: false`, Mimir has `multitenancy_enabled: false`, Tempo has no auth block —
the backends accept whatever they are handed, and everything protecting them is one shared
basic-auth credential at the Traefik edge. dkify runs on client work, so shipping an
exporter that writes every install's data into one un-partitioned tenant through a shared
credential is not a thing to hand to an external user. Fix the ingest path, then ship the
exporter.

---

## 2. The dk-alchemy work (do this first)

Tracked as **[data-kinetic/dk-alchemy#1597](https://github.com/data-kinetic/dk-alchemy/issues/1597)**.

### 2.1 The files, verified

| file | line | what it says today |
|---|---|---|
| `k8s/infrastructure/mimir/base/configmap.yaml` | 8 | `multitenancy_enabled: false` |
| `k8s/infrastructure/loki/base/configmap.yaml` | 8 | `auth_enabled: false` |
| `k8s/infrastructure/tempo/base/configmap.yaml` | — | no auth block at all |
| `k8s/edge/routes/base/otlp.yaml` | — | `otlp-basic-auth` middleware, secret `otlp-ingest-auth`, `removeHeader: true` |
| `k8s/infrastructure/alloy/base/values.yaml` | ~30–95 | one OTLP receiver → one batch processor → three exporters, **no tenant header anywhere** |

The Alloy pipeline as it stands:

```
otelcol.receiver.otlp "default"        (grpc 4317, http 4318)
  └─ otelcol.processor.batch "default"
       ├─ otelcol.exporter.prometheus "local_mimir" → prometheus.remote_write "mimir"
       ├─ otelcol.exporter.loki       "local_loki"  → loki.write "local"
       └─ otelcol.exporter.otlp       "local_tempo" → tempo:4317
```

The htpasswd secret is synced from Doppler by the DopplerSecret in
`k8s/infrastructure/doppler-secrets/` and is **not** in the repo. You will need Doppler
access to add per-sender credentials.

### 2.2 Order of operations

Steps 1 and 2 **must land in the same change**. Turning multitenancy on without Alloy
stamping the header makes every existing sender fail with a missing `X-Scope-OrgID`;
stamping a header the backends ignore does nothing. There are live senders today
(in-cluster pods and Vercel functions), so a half-landed change is an outage.

1. `multitenancy_enabled: true` (Mimir), `auth_enabled: true` (Loki), multitenancy on
   (Tempo).
2. Alloy stamps `X-Scope-OrgID` **from the authenticated identity** — see §3, this is
   harder than the issue implies.
3. Edge: one credential per sender, mapped to a tenant. Keep `retry`, `otlp-rate-limit`
   (50/s), `otlp-buffering` (4 MiB).
4. Grafana datasources gain the tenant header; dashboards get a tenant variable.
5. Issuance: `dkify auth login` returns the OTLP credential alongside the Carbon token.

### 2.3 A rollback plan is not optional here

Every existing sender breaks if step 2 is wrong. Before applying: know how to revert both
configmaps and the Alloy values in one action, and have a way to watch whether ingest
actually stopped — Grafana's own `up` series is the obvious canary, and it is written
through the same path you are changing.

---

## 3. Two findings that change the plan

Both were found while writing this handover. Neither is reflected in #1597 or in
`docs/telemetry.md`.

### 3.1 The edge deliberately destroys the identity Alloy is supposed to read

`k8s/edge/routes/base/otlp.yaml`:

```yaml
spec:
  basicAuth:
    secret: otlp-ingest-auth
    realm: dk-otlp
    # Do not forward the Authorization header to Alloy - it has no use for it,
    # and it would end up in request logs on the far side.
    removeHeader: true
```

`removeHeader: true` strips `Authorization` before the request reaches Alloy. So step 2 as
written — *"Alloy stamps `X-Scope-OrgID` from the authenticated identity"* — **cannot work
as-is**: by the time Alloy sees the request there is no identity in it.

That comment is right and should stay: forwarding the credential onward would put it in
Alloy's request logs, which is worse than the problem being solved.

The mechanism that reconciles the two is Traefik's `headerField` on the BasicAuth
middleware, which writes the **authenticated username** (not the credential) into a header
of your choosing:

```yaml
spec:
  basicAuth:
    secret: otlp-ingest-auth
    realm: dk-otlp
    removeHeader: true          # keep — the credential still must not travel
    headerField: X-Auth-User    # add   — the identity, without the secret
```

**Unverified:** I have not applied this or confirmed the Traefik version in the cluster
supports `headerField` on a CRD-defined middleware. Check that before designing around it.

Whatever you choose, the invariant is the one the issue already states and is the whole
point of the exercise: **the tenant must be derived from something the sender cannot set.**
If a sender can send its own `X-Scope-OrgID` and have it honoured, you have a convention,
not isolation. Alloy must overwrite, not default.

### 3.2 A single `attributes` processor cannot do the job

The issue proposes `otelcol.processor.attributes` / `transform`. Those act on span,
metric and log **attributes** — they do not set outbound HTTP headers, and the three
exporters take their headers **statically**:

- `prometheus.remote_write` — `headers` is a fixed map in config
- `loki.write` — `tenant_id` / headers, likewise fixed
- `otelcol.exporter.otlp` (Tempo) — `client.headers`, likewise fixed

So "one processor stamps the header" does not reach the wire.

**Unverified, and it is load-bearing for everything below it:** that the three exporters
take only static headers is from the component contracts, not from testing against the
Alloy version this cluster runs. The deployed config sets no headers at all, so there is
nothing in-tree to read it off. Check it first — if the deployed Alloy can set a
per-request tenant, most of this section evaporates.

The realistic options, none of which I have prototyped:

| option | shape | cost |
|---|---|---|
| **A. Fan out per tenant** | receiver → `otelcol.processor.routing` on the identity attribute → one exporter chain per tenant, each with its static `X-Scope-OrgID` | Alloy config grows per tenant; adding an install is a config change and a deploy |
| **B. Authenticating proxy** | Alloy exports to a small proxy in `infra` that maps credential → tenant and sets the header | one more component to run, but tenants become data rather than config |
| **C. Alloy-native dynamic headers** | whatever current Alloy offers for per-request tenant routing | **verify what exists in the deployed version before assuming it does** |

**This is a design decision, not an implementation detail.** Option A is simplest and
does not scale past a handful of installs; option B scales and adds a component. Pick it
deliberately, write down why, and say so in #1597 — do not let it be decided by whichever
was easiest to make work.

---

## 4. The dkify side (after dk-alchemy lands)

Tracked as **[dkify#13](https://github.com/data-kinetic/dkify/issues/13)**.

### 4.1 What already exists, and is the input

The run ledger, shipped in phase 2 and unchanged since:

```
.dk/runs/
  index.jsonl                     one line per run
  budget.json
  <run_id>/
    run.json                      the Run record — typed, atomic, redacted
    transcript.jsonl              events
    result.json
```

- `src/dkify/ledger/schema.py` — `Run`, `TokenUsage`, `GateResult`, `make_run_id`
- `src/dkify/ledger/store.py` — `Ledger`, `Ledger.transcript()`, `redact()`

`Run` already carries everything the span tree needs: `run_id`, `parent_run_id`, `command`,
`kind`, `agent`, `model_alias`, `model_id`, `feature`, `task_id`, `started_at`, `ended_at`,
`outcome`, `tokens`, `turns`, `cost_estimate_usd`, `cost_actual_usd`, `cost_is_stale`,
`gates`, `commit_sha`, `escalation_attempt`.

**The exporter is a projection of these files.** No new instrumentation, no change to the
executor's hot path, and an offline run stays exportable later.

### 4.2 ⚠ The transcript vocabulary is not what the design assumes

`docs/telemetry.md` maps transcript events onto spans:

> `run_start`→root span, `turn_start`/`assistant_message`→`dk.model`, `tool_call`→`dk.tool`,
> `gate_start`/`gate_end`→`dk.gate`, `reviewer_*`→`dk.review`, `commit`→`dk.commit`

**That mapping was written against the vendored distributor's recorder, not the core
ledger.** There are two transcript vocabularies in this repo and they are not the same:

| | events actually emitted |
|---|---|
| **core ledger** (`src/dkify/ledger`, used by `dkify auto` / `implement` / `swarm`) | `run_start`, `run_end`, `exception`, `timeout` — **four** |
| **vendored distributor** (`templates/scaffold-distributor/src/dkd`) | `turn_start`, `assistant_delta`, `thinking_delta`, `user_message`, `system_prompt`, `gate_start`, `commit`, `rollback`, `reviewer_request`, `reviewer_error`, `loop_halt`, `sandbox_violation`, `bench_start`, `bench_end`, `run_end` |

Neither emits `tool_call`, and neither emits `gate_end`. So:

- A projection written to the doc's mapping will produce **root spans and nothing else**
  for every core-ledger run — which is most runs — and it will look like it worked.
- Gate results are still available: they are on `Run.gates` as `GateResult` records
  (`name`, `command`, `exit_code`, `elapsed_ms`), not in the transcript. Project
  `dk.gate` spans from **the record**, not from events.

**Decide this explicitly, and record the decision:** either project the two vocabularies
separately and accept that core-ledger runs produce a shallower tree, or add the missing
events to the core ledger first. The second is more work and touches the hot path the
projection design exists to avoid. I would do the first, and say plainly in the docs that
core-ledger spans are shallower — a thin true tree beats a rich invented one.

Whichever you pick, **fix `docs/telemetry.md`'s mapping table in the same change.** It is
currently wrong, and it is the document the next person will trust.

### 4.3 Build order

1. **`src/dkify/telemetry/project.py`** — `spans_from_run(run, transcript) -> list[SpanRecord]`.
   Pure. Test it against fixture ledger records with no network anywhere near it. This is
   the piece worth getting right; everything else is plumbing.
2. **`src/dkify/telemetry/exporter.py`** — outbox at `.dk/telemetry/outbox/`, backoff
   1m → 5m → 30m → 2h → 12h over 8 attempts, then `outbox/dead/` and one log line.
   **Never in-process:** at command end, `subprocess.Popen(["dkify", "telemetry", "flush",
   "--quiet"], start_new_session=True)`. A hung endpoint must not hang a command — treat
   that as a hard rule and write the test that proves it.
3. **`src/dkify/telemetry/events.py`** — durable domain events to
   `POST /orgs/:orgId/harness/runs`. Needs the Carbon side first (§5).
4. **`dkify telemetry enable | preview | audit | flush | status`.**
5. **Consent**, and the `doctor` check — see §4.5.

### 4.4 The payload is a whitelist, by construction

Not a filtered passthrough: a **total projection** into an explicit shape. That is what
makes "no content leaves the machine" structurally true rather than a promise — adding a
field to `Run` later cannot leak it, because nothing copies unlisted keys.

Never sent: transcripts, prompts, diffs, file contents, **file paths**, gate
stdout/stderr tails, reviewer blocker text. Counts only.

The repository is identified by `dk.repo.remote_hash` — sha256 of the git remote — which
distinguishes repositories without naming a client. Deliberately absent: hostname,
username, any absolute path.

Write the test that asserts the whitelist from a **real** run record containing a client
path and a credential-shaped string, and assert neither appears in the payload. A test
built from a synthetic record proves nothing about the fields you forgot.

### 4.5 Two credentials, not one

They are different systems and the config has to model both:

| | endpoint | auth | source |
|---|---|---|---|
| OTLP | `otlp.datakinetic.com`, `http/protobuf` only | HTTP **Basic** | htpasswd, from Doppler |
| Carbon | `api.datakinetic.com` | Clerk **bearer** | `~/.dk/credentials.json` or `DK_API_TOKEN` |

`src/dkify/auth.py` already stores the Carbon credential (`Credential`: `org_id`, `token`,
`api_base`, `subject`, `label`, `expires_at`, `source`; file mode `0600`; env beats
profile; the token never prints). The OTLP credential needs somewhere to live in that same
file — **not** a second store, and **not** in the repo.

Consent: three keys all required (`telemetry.enabled`, `telemetry.org_id`, and the
per-sink `enabled`), plus `DK_TELEMETRY=0` as a kill switch that always wins.
`dkify telemetry enable` renders the exact payload from a real local run and requires
typed confirmation; it refuses if `org_id` is unset.

**Loose end to fix while you are here:** `docs/telemetry.md` says "`telemetry.otlp.enabled`
stays `false` and `doctor` says why". Neither the config key nor the doctor check exists
yet — that sentence describes the intended end state, not today. Either add the check as
part of step 5 (the natural home is beside `DK027`, which already reports the MCP server)
or reword it. Do not leave it reading as a description of current behaviour.

---

## 5. The Carbon side

`HarnessRun` is **not** in `packages/database/prisma/schema.prisma`. It needs to be, plus
routes under `apps/api/src/harness/`.

Follow the mesh work in that repo as the pattern — `apps/api/src/mesh/mesh.controller.ts`
and `packages/carbon-core/mesh/` are the shape to copy: `@ApiTags`, `ClerkGuard`, `orgId`
path param, documented 401/403.

Two things from that build that will bite again:

- **Prisma 7 requires a driver adapter.** A bare `new PrismaClient()` throws at *import*,
  before Nest starts. Use the shared client from `@repo/database`.
- **`import type` on a constructor parameter erases the DI token.** `useImportType` is off
  for `apps/api` for exactly this reason (carbon#31). `apps/api/src/app.module.test.ts`
  boots the module graph and catches both faults — run it.

`HarnessRun` is a separate model from `Run` on purpose: Carbon's `Run.workItemId` is a
required FK and the model carries E2B `sandboxId` and blob URLs, none of which a laptop run
has. `HarnessRun.id` **is** the dkify `run_id`, so upsert is idempotent without an
`Idempotency-Key` header.

---

## 6. Acceptance

Do not call this done before all of these hold.

**dk-alchemy**

- [ ] Two senders with different credentials write, and neither can read the other's data
      through Grafana
- [ ] A sender setting its own `X-Scope-OrgID` is **overridden**, not honoured — test this
      explicitly; it is the difference between isolation and a convention
- [ ] Every existing in-cluster and Vercel sender still ingests after the change
- [ ] Revoking one credential stops exactly that sender

**dkify**

- [ ] `dkify telemetry preview <run_id>` renders the exact payload, offline, with no network
- [ ] The whitelist test passes against a real run record containing a client path and a
      credential-shaped string
- [ ] `DK_TELEMETRY=0` suppresses everything, including the detached flush
- [ ] A hung endpoint does not delay a command by more than the spawn — asserted, not assumed
- [ ] A trace from a real local run appears in Grafana under the right tenant, and under no
      other

---

## 7. Decisions to bring back rather than make alone

1. **Alloy fan-out vs authenticating proxy** (§3.2). Changes what adding an install costs
   for the life of the system.
2. **Whether to enrich the core ledger's transcript** (§4.2) or accept shallower spans for
   core-ledger runs.
3. **Who may enable telemetry on a client repo.** `doctor` warns when telemetry is on in a
   repo whose remote is outside the org's known GitHub orgs — is a warning enough, or
   should it refuse? The design says warn; nobody has been asked.

---

## 8. Reference map

**dkify** — `docs/telemetry.md` (the design) · `src/dkify/ledger/{schema,store}.py` (the
input) · `src/dkify/auth.py` (credentials) · `src/dkify/doctor.py` (`DK027` is the nearest
model for a new check) · `docs/mcp.md` (recent example of a doc written alongside the code)

**dk-alchemy** — `k8s/edge/routes/base/otlp.yaml` · `k8s/infrastructure/alloy/base/values.yaml` ·
`k8s/infrastructure/{mimir,loki,tempo}/base/configmap.yaml` · `k8s/infrastructure/doppler-secrets/`

**carbon** — `packages/database/prisma/schema.prisma` · `apps/api/src/mesh/` (the pattern) ·
`apps/api/src/app.module.test.ts` (run it)

**Issues** — dkify#13 · dk-alchemy#1597 · carbon#31 (context on the DI hazard)

---

## 9. One piece of advice

The reason phase 7 was left undone is not that it is hard. It is that shipping it before
the ingest path is partitioned would put one client's telemetry where another client's
credential can reach it, and that is the kind of thing which is invisible until it is very
visible.

The ordering in this document is the whole point. Resist doing the dkify half first
because it is the more enjoyable half — a finished exporter with nowhere safe to send is
pressure to send it anyway.
