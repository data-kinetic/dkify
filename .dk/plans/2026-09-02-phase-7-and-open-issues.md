# Plan — Phase 7 (telemetry) and the remaining open issues

**Status:** proposed — nothing in this file is started
**Created:** 2026-09-02 · **Reviewed:** 2026-09-03 — every live-service probe and repo
status below re-verified; nothing has changed that alters the order of work. Deltas
since creation: new dkify#27 surfaced, carbon shipped hardening (#56/#57, no harness
work), dk-alchemy#1597 still untouched. See §1 notes and §2 re-probe.
**Scope:** confirm what remains for Phase 7 (dkify#13), the `upgrade --adopt` bug
(dkify#26), verified against the live API at `api.datakinetic.com` — and order it so
nothing is built against a sink that is not there yet.
**Predecessor docs:** `docs/handover-phase-7.md`, `docs/telemetry.md`,
`docs/plan-2026-09-01-consumers-and-telemetry.md` · companion carbon plan:
`data-kinetic-carbon-monorepo/.dk/plans/2026-09-02-harness-runs-and-phase-7.md`.

---

## 1. Review of the open GitHub issues

Three issues are open on `data-kinetic/dkify` (checked 2026-09-03, repo `main` @
`08db2a6` — HEAD unchanged since the plan was written; v2.0.0):

| # | Title | Type | Blocked by | Status of the work |
|---|---|---|---|---|
| 13 | Phase 7 — telemetry exporter | feature | dk-alchemy#1597 | **Not started.** `src/dkify/telemetry/` does not exist; no `dkify telemetry` command; no `telemetry:` config key; no doctor check; no tests. |
| 26 | `upgrade --adopt` dead-ends without `config.yaml` | bug | — | **Not fixed.** Confirmed in `src/dkify/scaffold/upgrade.py` (the `config.yaml` existence check at ~L210 exits before any adopt logic runs). |
| 27 | goose integration never instructs the agent to write `dk.result.v1` — autonomous phases cannot chain (empty-prompt failures) | bug | — | **New 2026-09-03, not fixed.** Adjacent to phase 7, not part of it: it is about the *result channel* of a run (`result_channel` in the ledger), which is exactly the field the telemetry projection reads. See §3.4. |

`data-kinetic/dk-alchemy#1597` is the phase-7 tenancy blocker and is **still OPEN, with
no work started** as of 2026-09-03. dk-alchemy's `main` has moved since (2.0.486-era
goose-agent registration and `DK_RESULT_V1` sentinel-recording recipes — which is *why*
#27 was filed — plus an unrelated netpol fix #1659), but **nothing touching
otlp/tenant/alloy/mimir/loki/tempo has landed** (`git log --since 2026-09-01` scan). The
`headerField: X-Auth-User` proposal and the A/B/C fan-out decision from #1597's comments
remain unimplemented and undecided.

---

## 2. What was tested directly against `api.datakinetic.com`

All tests were unauthenticated or used a bogus bearer, so nothing was written and no
credential was involved. `401` on a protected route = route **exists** behind Clerk auth;
`404` = route **does not exist**. Tested 2026-09-02 and **re-probed unchanged on
2026-09-03**:

| Test | Result | Meaning |
|---|---|---|
| `GET https://api.datakinetic.com/health` | **200** `{"status":"ok"}` | API is live and healthy (both days). |
| `GET /health/rls` | **200** `enforced`, `canBypassRls: false` | RLS gate for the mesh switch is met; any new tenant table must carry `ENABLE+FORCE+org_isolation` or CI's whole-set assertion fails. |
| `GET /docs` (Swagger UI) / `GET /docs-json` | **200** / **200** | OpenAPI spec published; full live route map (28 routes). |
| `GET /orgs/:orgId/mesh/projects`, `/handoffs`, `/decisions`, `/digest` (fake bearer) | **401** | Mesh module **is deployed** — matches `HttpBackend` in `src/dkify/mesh/backends/http.py`. |
| `POST /orgs/:orgId/harness/runs` (fake bearer + idempotency header) | **404** (both days) | **`HarnessRun` route does NOT exist** — the phase-7 durable-events sink is not deployed. |
| OpenAPI spec scan for `harness` / `telemetry` / `HarnessRun` / `otlp` / `span` | **absent** | No telemetry surface anywhere in the Carbon API. |
| `POST https://otlp.datakinetic.com/v1/{traces,logs,metrics}` (no creds) | **401** | OTLP ingest is live and Basic-auth protected — still the single shared edge; the per-tenant partition (#1597) is not verifiable/rolled out from here. |

**Delta since 2026-09-02:** carbon-api prod was promoted (PR #57 → `main-0bee5ce4`,
"running-services hardening — queue resilience, RLS convergence, creds, CORS, Neon
isolation") plus a Neon app-role repoint commit — the API surface moved underneath, but
**nothing in that change added harness routes** and the 404 stands. This also means the
`stack-readiness.md` §10.3(1) build-gate is resolved (image builds and promotes again)
— the harness work has no pipeline blocker on the carbon side.

### What this confirms

1. **The Carbon side of phase 7 is not started, not just "behind auth".** The route the
   exporter must hit (`POST /orgs/:orgId/harness/runs`) returns 404 and no harness path
   exists in the OpenAPI spec. Building `events.py` against it today would build against
   a sink that does not exist.
2. **The mesh endpoints dkify already talks to are live** — the `on-http` mesh backend
   is already wired to a real API. Not a phase-7 dependency, but the pattern the harness
   routes must copy.
3. **OTLP is reachable but only behind the shared credential** — exactly the state
   `docs/telemetry.md` describes, so `telemetry.otlp.enabled` must stay `false` until
   #1597 lands. No live-cluster test can prove tenancy isolation yet.
4. **No credentials exist on this machine** (`~/.dk/credentials.json` absent, no
   `DK_API_TOKEN`). A real end-to-end auth + mesh round-trip against the live API is
   listed in §6 as an env prerequisite, not something this review could run.

---

## 3. Phase 7 — what needs to be completed (issue #13)

Follow `docs/handover-phase-7.md` §4 build order and `docs/plan-2026-09-01` §1–3. The
four §5 unknowns are answered (2026-09-01), so the exporter itself is **pure and
network-free and can start now**; only *shipping* to the shared `otlp.datakinetic.com`
credential awaits the partition.

### 3.1 dkify side (in this repo)

1. **`src/dkify/telemetry/project.py`** — the pure projection
   `spans_from_run(run, transcript) -> list[SpanRecord]`, tested against **fixture
   ledger records** with no network anywhere near it. This is the piece worth getting
   right. Input already ships: `Run` / `GateResult` / `TokenUsage` in
   `src/dkify/ledger/schema.py`, store in `src/dkify/ledger/store.py`.
2. **Fix the span-mapping doc in the same change.** `docs/telemetry.md`'s event→span
   mapping is wrong — it was written against the vendored distributor, not the core
   ledger. Core ledger emits only `run_start | run_end | exception | timeout`; neither
   vocabulary emits `tool_call` or `gate_end`. **Project `dk.gate` spans from
   `Run.gates` (`GateResult`), not from transcript events.** Record the decision:
   accept shallower spans for core-ledger runs (recommended), rather than enriching the
   hot path. A thin true tree beats a rich invented one.
3. **Whitelist test from a REAL run record.** Build it from a run containing a client
   path and a credential-shaped string; assert neither appears in the payload. Never a
   passthrough dict. `dk.repo.remote_hash` = sha256 of the git remote. No hostname,
   username, absolute path, transcript, diff, file content, gate tail, or reviewer text.
4. **`src/dkify/telemetry/exporter.py`** — outbox at `.dk/telemetry/outbox/`, backoff
   1m → 5m → 30m → 2h → 12h, eight attempts, then `outbox/dead/` + one log line.
   **Never in-process:** at command end spawn
   `dkify telemetry flush --quiet` detached (`start_new_session=True`). Write the test
   proving a hung endpoint cannot delay a command by more than the spawn. Validate the
   payload against `schemas/dk.run.v1.json` before it leaves the machine (§1 of the
   consumers plan).
5. **`src/dkify/telemetry/events.py`** — durable domain events to
   `POST /orgs/:orgId/harness/runs`. **Depends on the Carbon side (§3.3).** Model both
   credentials: OTLP HTTP Basic + Carbon Clerk bearer. The OTLP credential lives in the
   existing `~/.dk/credentials.json` (`src/dkify/auth.py`) — a second store, not a new
   file, and never in `.dk/`.
6. **`dkify telemetry enable | preview | audit | flush | status`** — register the
   typer app in `src/dkify/cli.py`. `preview <run_id>` renders the exact payload
   offline with no network and works before anything is enabled. `audit <run_id>`
   re-renders from the deterministic projection against `.dk/telemetry/sent.jsonl`.
7. **Consent + doctor.** Three keys **all** required (`telemetry.enabled`,
   `telemetry.org_id`, per-sink `enabled`), `DK_TELEMETRY=0` always wins (suppresses
   everything including the detached flush — test it). `enable` renders the exact payload
   from a real local run and requires typed confirmation; refuses if `org_id` unset.
   Add the `telemetry:` block default to config handling, and the doctor check that says
   plainly why `telemetry.otlp.enabled` is `false` while #1597 is open — natural home
   beside `DK027`. This also fixes the `docs/telemetry.md` claim that describes an
   intended end state as current behaviour.
8. **Transport detail to keep honest:** a projection built to the current wrong doc
   produces root spans for every core-ledger run and *looks like it worked* — the gate
   projection test (fixture with `Run.gates`) is the guard. Verify against `/docs-json`
   that `POST /orgs/:orgId/harness/runs` exists before merging `events.py` (see §6).

### 3.2 dk-alchemy side (blocker, #1597) — not this repo, but the gate

Tenancy partition at the OTLP edge: Mimir `multitenancy_enabled`, Loki `auth_enabled`,
Tempo auth, Alloy stamps `X-Scope-OrgID` **from the authenticated identity** (derived,
never honouring a sender-set header — `headerField: X-Auth-User` added on the **live**
route per §4a), one credential per sender, Grafana datasource tenant headers, rollback
plan. Two senders must not read each other's data; revoking one credential stops exactly
that sender.

**Status 2026-09-03:** untouched. No commit in dk-alchemy since 2026-09-01 touches
otlp/tenant/alloy/telemetry; the A/B/C fan-out decision (#1597 comments) is still
undecided. Nothing here gates the pure dkify-side work (§5, steps 2–3) — only shipping
OTLP and closing #13.

### 3.3 Carbon side (HarnessRun) — separate repo, gates step 3.1.5

`HarnessRun` in `packages/database/prisma/schema.prisma` + routes under
`apps/api/src/harness/`, copying the mesh module (`@ApiTags`, `ClerkGuard`, `orgId` path
param). Known hazards from the last build: Prisma 7 driver adapter (use `@repo/database`
shared client), and `import type` on a constructor parameter erasing the DI token — run
`apps/api/src/app.module.test.ts`.

**Status 2026-09-03:** a plan now exists for this exact work —
`data-kinetic-carbon-monorepo/.dk/plans/2026-09-02-harness-runs-and-phase-7.md` (model +
migration with RLS, `carbon-core/harness` service, `apps/api/src/harness` controller,
app.module wiring + boot test, dead-anchor fix, deploy + live 401-probe verification) —
but **nothing in it has been executed**. `HarnessRun` is still absent from
`schema.prisma`, `apps/api/src/harness/` does not exist, the live route still 404s, and
`docs/stack-readiness.md` still anchors to a nonexistent `docs/telemetry.md`. The
pipeline gate that previously blocked carbon deploys (`stack-readiness.md` §10.3(1-2),
broken image build / no promotion) is **resolved** (PR #57 promoted), so this work has no
infra blocker. RLS gate already met (`/health/rls` → `enforced`).

### 3.4 Adjacent, not phase 7: dkify#27 (goose does not write dk.result.v1)

Filed 2026-09-03: the goose integration never instructs the agent to write
`dk.result.v1`, so autonomous phases cannot chain (empty-prompt failures). It is **not**
part of the telemetry exporter, but it is in the same ledger surface — `result_channel`
is a `Run` field (`schema.py`) and a `dk.run.v1` property, and the phase-7 projection
reads runs. Two interactions with this plan:

- The telemetry whitelist test (§3.1 step 3) should assume a run can arrive with
  `result_channel: "none"` or `"sentinel"` and still project cleanly — a goose run that
  never wrote `dk.result.v1` is not a run to skip or to fail on.
- Fix #27 before or alongside the phase-7 projection if the ledger is touched anyway
  (it is a small, self-contained fix on the goose recipe side). It does not change the
  build order below; it rides along.

---

## 4. Issue #26 — what needs to be completed

Fix in `src/dkify/scaffold/upgrade.py` (and `doctor.py`, tests in `tests/test_upgrade*.py`):

1. **`upgrade --adopt` must not require `config.yaml`.** If `.dk/` exists with no
   `config.yaml`, either seed a minimal config + `manifest.json` (no other writes), or
   exit non-zero with a diagnosis that names the files it saw and the next command. The
   one-line "not found" is not a diagnosis.
2. **Do not route this state to `init --force`.** Adopt/upgrade is the on-ramp for
   "there is already a `.dk/`"; force-init is a reinstall.
3. **`init --force` over a foreign `.dk/` must not silently replace it.** List
   non-scaffold files, back them up (the `.dk/.upgrade-backup/` contract `upgrade
   --force` already has), and print what will be overwritten before writing.
4. **Stop documenting `git checkout AGENTS.md CLAUDE.md` as the restore.** Init already
   has marker-aware context writes. If a restore ritual remains, operate on the files
   that actually exist and do not fail the whole sequence when one is absent.
5. **`dkify doctor` must not suggest `upgrade --adopt` when the manifest is absent**
   unless `config.yaml` is present — distinguish "pre-manifest dkify project" from
   "`.dk/` is not a dkify project" (mirrors the DK040 severity question in the
   consumers plan §5: a silent-mesh warning class).

Acceptance (from the issue): the `no-hype-ai/rocksteady` shape (docs-only `.dk/`,
`CLAUDE.md` at root, `AGENTS.md` only under `workspace/`) can be brought onto the current
scaffold without a hand-copied backup and without a failed `git checkout AGENTS.md`.

---

## 5. Recommended order of execution

1. **dkify#26 first** — small, self-contained, unblocks real repos today, zero external
   dependencies, exercise the whole scaffold test surface.
2. **Phase 7 — dkify steps 1–4** (pure projection, doc fix, whitelist test, exporter
   + outbox + detached-flush test, schema validation) — network-free, no blocker
   required, merges safely before the sinks exist. **#27 rides along**: the whitelist
   test must tolerate `result_channel: none|sentinel` (goose runs that never wrote
   `dk.result.v1`), and the recipe fix is a small independent PR if picked up here.
3. **Carbon: `HarnessRun` model + routes** — **plan exists and is ready to execute**
   (`data-kinetic-carbon-monorepo/.dk/plans/2026-09-02-harness-runs-and-phase-7.md`);
   no infra blocker (image builds/promotions restored). Confirm it landed via
   `/docs-json` + the 401 probe — unblocks `events.py`.
4. **Phase 7 — dkify steps 5–7** (events against the now-live route, telemetry CLI,
   consent/doctor) — gated on step 3.
5. **dk-alchemy#1597 lands** → enable `telemetry.otlp.enabled`, run the full live
   Grafana acceptance (§6), then close #13.

---

## 6. Verification checklist

Env prerequisites (not satisfiable in an unauthenticated review):
- [ ] A live `~/.dk/credentials.json` or `DK_API_TOKEN` + `DK_ORG_ID` for a real org
- [ ] `dkify auth login` health check passes against `api.datakinetic.com` (200)
- [ ] `POST /orgs/:orgId/harness/runs` returns **401, not 404** from `/docs-json`/probe
      before `events.py` ships

Phase 7:
- [ ] `dkify telemetry preview <run_id>` renders the exact payload, offline, no network
- [ ] whitelist test passes against a real run record containing a client path and a
      credential-shaped string
- [ ] whitelist test also passes for a run with `result_channel: "none"`/`"sentinel"`
      (goose runs from #27) — projects cleanly, no crash, no skip
- [ ] `dk-gate` spans projected from `Run.gates`, not transcript (`run_start`-only run
      still yields gate spans)
- [ ] `DK_TELEMETRY=0` suppresses everything including the detached flush
- [ ] a hung endpoint does not delay a command by more than the spawn (asserted test)
- [ ] payload validates against `schemas/dk.run.v1.json` before it leaves the machine
- [ ] a trace from a real local run appears in Grafana under the right tenant and no
      other (post-#1597; live API)

dkify#26:
- [ ] `upgrade --adopt` adopts (or names files + next command) on a `.dk/` with no
      `config.yaml`
- [ ] `init --force` over a foreign `.dk/` lists and backs up non-scaffold files
- [ ] `doctor` does not recommend `--adopt` unless `config.yaml` is present
- [ ] rocksteady-shaped repo reaches current scaffold with no hand-copied backup and no
      failed `git checkout AGENTS.md`

---

## 7. Decisions to bring back rather than make alone (carried from the handover)

1. Alloy fan-out (A) vs authenticating proxy (B) for the OTLP tenant stamp — makes
   adding an install cost config-and-deploy vs data for the life of the system.
2. Accept shallower core-ledger spans (recommended, §3.1 step 2) vs enriching the
   transcript hot path.
3. Whether `doctor` should **warn** or **refuse** when telemetry is on for a repo whose
   remote is outside known orgs — design says warn; nobody has been asked.
