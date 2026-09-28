# DK-OS /v1 plan for dkify 3.0: mesh, fleet, config and agent messaging

Sep 25, 2026 · @Nick King

**Revision 2.** DK-OS should serve everything dkify 3.0 needs under `/v1`, in one enrolment piece (dkify #372, option B). That is more than the mesh: the checkout must register as a workspace and report liveness, and the workstation needs a gateway model key. Two new capabilities sit on the same foundations: central config (org → project → repository, org-lockable) and agent messaging (inboxes and threads, with handoffs as tracked tasks). Nothing here is implemented. T159 stays held until you sign off.

## dkify 3.0 coverage

**DK-OS already serves 6 of dkify 3.0's 11 server needs. Mesh, fleet sessions and the workstation model key are the gaps that block enrolment.** Today every dkify remote call still uses Carbon's `/orgs/{clerkOrgId}/…` shape, and none sends `X-DKOS-Org`. The one exception is the sandbox ingest poster (#403). Source: dkify main `13fdead`, milestones `3.0.0` and `DK-OS enrolment`. There is no W6–W8.

| Need | dkify issue | DK-OS today | Gap and proposal |
| --- | --- | --- | --- |
| Sign-in: Clerk PKCE with a dkify `azp`, org keys `dkos_…`, scope 403 distinct from 401 | #370 (W3) | Key verifier and issue/revoke done (T050, T055) | Register a **dkify CLI Clerk client**. dkify still defaults to the gladys connector id (#67). Add it to `CLERK_OAUTH_CLIENT_IDS` |
| Org slug and memberships | #370, #372 | `GET /v1/session` done (T054) | none |
| Projects and repositories for enrolment | #372 | `GET /v1/projects`, `/:id/repositories` done (T064) | Confirm `fullName` is returned; dkify matches `github.com/<fullName>` |
| Capabilities handshake | #402, #372 | none | `GET /v1/capabilities` (T159) |
| Run sync v2 with the Feature section | #372, #402 | `POST /v1/run-sync` done (T078), deduping Features on `content_hash` | Accept `form: summary` graphs (over 500 nodes or 5000 edges) |
| Sandbox ingest | #403 / #404 | Ingest done (T073); T157 shim | Re-pin `dk.execution.result.v2` (`deliveryError`), then retire the shim (T161) |
| Routing policy with ETag | #371 (W4) | T094, Stage 4, pending | Also readable from the sandbox via `DK_ROUTING_POLICY_URL` with the run credential |
| Jev decisions | #369 (W2) | `POST /v1/decisions/:point` done today (T089) | none |
| Workstation model key for gateway egress | #369 (W2) | **none** | `POST /v1/orgs/:org/model-keys` minting a LiteLLM virtual key under the org team (new task) |
| Mesh reads and writes | #372 (W5) | **none** | `/v1/mesh/*` (sections below) |
| Workspace registration, agent sessions, heartbeats | #372 (enrol step 4) | **none** | `/v1/fleet/*` (Fleet section) |

**Carbon-only surfaces with no `/v1` plan**, each needing a keep-or-retire call (see Decisions):

- leased local workers (`fleet/workers/*`)
- GitHub repository grants (`auth github`)
- feature publication (`features/sync`)
- execution-profile CRUD
- run dispatch with refinement context

Under #90 the legacy platform verbs are already retired from dkify 3.0.

## The gap

dkify's `on-http` mesh client is real code on dkify main (`2d82ff2`), but it speaks Carbon's API: every call goes to `{api_base}/orgs/{clerk_org_id}/mesh/...`. None of the DK-OS `/v1` contract exists in dkify yet. DK-OS has no mesh routes at all: `api-v1.md` lists only `POST /v1/run-sync` for enrolled dkify, and the scope catalogue has no `dkos:mesh:*` entry.

| Concern | dkify today (Carbon shape) | DK-OS /v1 target (dkify #372, #370) |
| --- | --- | --- |
| Path | `/orgs/:clerkOrgId/mesh/*` | `/v1/mesh/*` |
| Org | in the path, Clerk org id | `X-DKOS-Org: <slug>` header; slug resolved once via `GET /v1/session` |
| Auth | Bearer from `dkify auth login` | Clerk PKCE token (people) or `dkos_<prefix>_<secret>` org key (machines) |
| Scopes | none checked | `dkos:mesh:read`, `dkos:mesh:write` |
| Run sync | `POST /orgs/:org/runs/sync` | `POST /v1/run-sync` (already live on staging) |
| Capabilities | `GET /orgs/:org/capabilities` | `GET /v1/capabilities` |

What the mesh carries is narrow: five record types from dkify's `dk.mesh.v1` schema. They are **projects** (a checkout's mesh membership), **status** (one writer per project: branch, active spec, stage, what it blocks on), **handoffs** (a request from one project to another, with responses, open or closed), **decisions** (dated, slugged, can be superseded) and a read-only **digest** that summarises them. Graph and stage status do not travel on the mesh; they arrive in the run-sync `feature` section (#402), which T078 already stores.

## Proposed route surface

Keep dkify's resource layout one-for-one under `/v1/mesh/`, so dkify's `HttpBackend` changes only its base path, headers and auth. Every route is org-scoped by `X-DKOS-Org` and runs inside the org's RLS transaction, like run-sync. Writes return a JSON object (never 204), because dkify treats an empty body as "unavailable" and re-queues the write forever.

| Method | Path | Scope | Body | Returns |
| --- | --- | --- | --- | --- |
| PUT | `/v1/mesh/projects/:name` | `dkos:mesh:write` | `{tag, repositoryId?, repoRemote, repoPath, agents[]}` | the project, echoing `name` and `repositoryId` |
| GET | `/v1/mesh/projects?tag=` | `dkos:mesh:read` | — | bare list, `offset` + `limit` (up to 500) |
| GET | `/v1/mesh/projects/:name/status?tag=` | `dkos:mesh:read` | — | status with `revision`; 404 when never published |
| PUT | `/v1/mesh/projects/:name/status` | `dkos:mesh:write` | `{tag, branch, activeSpec, stage, activity, blockingOn[], blockedByUs[], notes}` + `If-Match: <revision>` | status with the new `revision` |
| POST | `/v1/mesh/handoffs` | `dkos:mesh:write` | `{tag, fromProject, toProject, topic, body}` | handoff with `id`, `state: OPEN`, `revision` |
| GET | `/v1/mesh/handoffs?tag&state&project&role` | `dkos:mesh:read` | — | bare list; filters honoured exactly |
| GET | `/v1/mesh/handoffs/:id` | `dkos:mesh:read` | — | handoff with `revision` |
| POST | `/v1/mesh/handoffs/:id/responses` | `dkos:mesh:write` | `{message}` | the handoff |
| POST | `/v1/mesh/handoffs/:id/close` | `dkos:mesh:write` | `{reason}` + `If-Match` | the handoff; closing a closed one returns it unchanged |
| POST | `/v1/mesh/decisions` | `dkos:mesh:write` | `{tag, title, slug, decidedOn, projects[], body}` | `{decision, created}`; the same `slug` returns the existing one with `created: false` |
| GET | `/v1/mesh/decisions?tag&since` | `dkos:mesh:read` | — | bare list |
| GET | `/v1/mesh/digest?tag&project&stale_days&expiry_days` | `dkos:mesh:read` | — | `{tag, projects, staleProjects[], openHandoffs, expiredHandoffs, handoffsToMe, recentDecisions[], generatedAt}` |
| GET | `/v1/capabilities` | any authenticated principal | — | `dk.capabilities.v1` (see Capabilities) |

`DELETE /v1/mesh/projects/:name`, `POST /v1/mesh/import` and `/decisions/:id/reconciliation` are left out of T159 (see In and out of scope). The mesh read routes also serve the web app's `/mesh` page (T138).

## Identity, org and scopes

No new auth is needed: the mesh routes reuse what Stage 2 already shipped. The DK-OS half of dkify W3 exists today; the dkify half does not.

- **Who calls.** A person via the CLI's Clerk PKCE token, or a machine via an org API key `dkos_<prefix>_<secret>` (T050 verifier, T055 issue and revoke). Both arrive as `Authorization: Bearer`.
- **Which org.** `X-DKOS-Org: <slug>`, required and checked against the principal's memberships (403 otherwise), with no default org. dkify resolves the slug once at `mesh init` from `GET /v1/session` (T054, which already returns `slug` and `clerk_org_id` per membership) and stores it.
- **New scopes.** `dkos:mesh:read` for the list, status, handoff, decision and digest reads; `dkos:mesh:write` for every mesh write. One write scope, not one per record type: the mesh is one coordination surface, and a key that may publish status may equally open a handoff.
- **Who holds them.** Org members get both by default. An org key carries whichever the admin grants; the enrolment key for this repository gets `dkos:runs:write`, `dkos:mesh:read` and `dkos:mesh:write`.
- **Contract drift.** The scope catalogue test ties `packages/auth/src/scopes.ts` to `api-v1.md`, so T159 must add the mesh routes to `api-v1.md` in the same change. T159's row does not declare that file yet.
- **User-Agent.** Like run-sync, mesh writes require `User-Agent: dkify/<version>`, so DK-OS can refuse a client too old to speak the `/v1` contract.

## Data model

Five new mesh tables, plus \`agent\_sessions\` from the Fleet section, in one migration (`0006_mesh`). Each gets `org_id`, `ENABLE` + `FORCE ROW LEVEL SECURITY` and the same `org_isolation` policy on `app.current_org_id` as every other org table, so the whole-schema RLS test (28 tables today) covers them with no new test code. Staleness and expiry are computed at read time, never stored, exactly as dkify does.

| Table | Key | Main columns | Notes |
| --- | --- | --- | --- |
| `mesh_projects` | (org, tag, name) | `repository_id?` FK, `repo_remote`, `repo_path`, `agents[]`, `enrolled_at`, `last_seen_at` | links a mesh project to a DK-OS Repository when `repositoryId` is sent |
| `mesh_statuses` | (org, tag, project) | `branch`, `active_spec`, `stage`, `blocking_on[]`, `blocked_by_us[]`, `notes`, `revision` int, `updated_by`, `updated_at` | one row per project; `revision` increments on every write |
| `mesh_handoffs` | id uuid | `tag`, `from_project`, `to_project`, `topic`, `body`, `state` OPEN/CLOSED, `opened_*`, `closed_*`, `close_reason`, `revision` | index on (org, tag, state) and on each project column |
| `mesh_handoff_responses` | id uuid | `handoff_id` FK, `message`, `created_by`, `created_at` | append-only (no UPDATE or DELETE grant to `dkos`) |
| `mesh_decisions` | (org, tag, slug) | `title`, `decided_on` date, `projects[]`, `body`, `status` accepted/superseded, `superseded_by?` | the slug is the natural key, so a replayed POST is harmless |

**Idempotency** reuses T111's `common/idempotency.service` (the `(org, actor, tool, key)` tuple and stored response) rather than a mesh-only table. That makes T159 depend on T111, which is also in Stage 4.

**`updated_by` / `created_by`** hold the principal: the user id for a person, the API key prefix for a machine, following the audit convention.

**Not stored here:** graph and stage status (the `features` table, via run-sync), fleet presence and heartbeats (out of scope), and execution events (run ingest).

## Protocol rules

These match what dkify's client already does, so the server absorbs its quirks instead of forcing a second dkify release.

1. **Idempotency-Key.** Accepted on every write and required on none. Both shapes dkify sends are valid: a UUID (mesh backend) and `sha256:<hex>` (enrolment helper). A repeat of the same key and body returns the stored response; the same key with a different body returns 422 `idempotency_mismatch`.
2. **Natural-key dedupe where dkify sends no stable key.** A decision POST with an existing `slug` returns `{decision, created: false}`. Closing a closed handoff returns it unchanged. Responses are append-only, so a duplicate response is the one accepted risk (dkify mints a fresh key per call).
3. **Revisions.** `revision` is an integer, starting at 1. A status PUT or handoff close with `If-Match: <n>` that does not match returns **409** with `{error, currentRevision}`. A first status publish with no `If-Match` creates the row. A later PUT without `If-Match` is last-writer-wins and still increments the revision.
4. **Status codes dkify understands.** 401 for bad auth, 403 for a missing scope or a foreign org, 404 for a missing record, 409 or 412 for a conflict, 422 for validation. 422 is a conflict to dkify: its queue stops and surfaces it, which is the right outcome for a malformed write.
5. **Ordering.** dkify replays queued writes in random order. A status PUT or handoff for a project not yet enrolled **creates the project row implicitly** (tag, name only) instead of returning 404, because 404 is a hard error in dkify and would strand the queue. The later project PUT fills in the rest.
6. **Responses.** Every write returns a JSON object. PUT project echoes `name` and `repositoryId`. List routes return a **bare JSON array**, because dkify's fleet code rejects `{items: [...]}`.
7. **Pagination.** Mesh lists use `offset` + `limit` (limit up to 500), not the signed cursors every other `/v1` list uses (T060). Each page is one bounded org-scoped query, and dkify stops at a short page. This is a documented exception in `api-v1.md`.
8. **Filters.** `state=OPEN|CLOSED` is uppercase, `role=from|to`, and `project`. dkify rejects a page containing rows that break the filter, so every filter is applied in SQL.
9. **Size limits.** 64 KB per mesh write body, 16 KB for `notes`, `body` and `message` each, 50 entries in any array. The rate limits are the global defaults: 120 writes and 600 reads per minute per principal.

## Fleet: workspaces, sessions and heartbeats

**Enrolment cannot finish without a workspace receipt, so fleet registration joins the mesh work.** Revision 1 assumed run-sync's Workspace upsert was enough. It is not: `dkify mesh enroll` calls `POST fleet/workspaces/register` and stores the returned id. Agent sessions and heartbeats also feed the `/fleet` page (T138), and they are the live directory that agent messaging addresses.

| Method | Path | Scope | Returns |
| --- | --- | --- | --- |
| POST | `/v1/fleet/workspaces` | `dkos:mesh:write` | `dk.workspace.receipt.v1 {workspace:{id, orgId, repositoryId, workspaceKey}, heartbeat:{intervalSeconds: 30, staleAfterSeconds: 120}}`. Idempotent on `workspaceKey`; upserts the existing `workspaces` row |
| POST | `/v1/fleet/agent-sessions` | `dkos:mesh:write` | `dk.session.receipt.v1`. Idempotent on `session_key`. Carries the dkify namespace name (`org/program/project/focus`) |
| POST | `/v1/fleet/agent-sessions/:id/heartbeat` | `dkos:mesh:write` | \`dk.heartbeat.receipt.v1 {liveness: active |
| GET | `/v1/fleet?tag&limit&offset` | `dkos:mesh:read` | `dk.fleet.v1` snapshot |

- **Heartbeat policy is 30s / 120s.** dkify's worker hard-requires those values, so the server returns them rather than choosing its own.
- **Liveness is computed, not stored.** A session is stale when its last heartbeat is older than 120s, following the mesh rule.
- **One new table, `agent_sessions`**, org-scoped with RLS, linked to `workspaces`, holding the namespace name, state and `last_heartbeat_at`. The `workspaces` table gains `workspace_key`.
- **Leased local workers** (`fleet/workers/*`, claim and renew of hosted runs on a developer machine) are **not** included. DK-OS runs in E2B, and no dkify issue asks for local leasing. See Decisions.

## Central config

**Serve one effective dkify config per (org, project, repository), where org values act as caps a repo can only tighten.** dkify has no server tier today. Its precedence is packaged default < `~/.dk` < `.dk/` < env < flag, and no dkify issue proposes central config. So this is new work on both sides. It generalises the routing policy T094 already serves with an ETag.

**Layers and merge.** `org` → `project` → `repository` are held on the server. The local `.dk/config.yaml` applies last, under the server's constraints. The merge follows GitHub rulesets ("more restrictive, never less") and Claude Code managed settings.

| Kind of key | Merge | Examples |
| --- | --- | --- |
| Scalar | most specific wins, unless locked | retry counts, timeouts, verbosity |
| Allow-list | intersect | `allowed_models` |
| Deny-list, required list | union | `denied_models`, `gates.required[]`, `escalation.human_required_for[]` |
| Budget | minimum (ceiling) | `budgets.daily_usd`, distributor concurrency |
| Ordered enum | maximum (floor) | `jev.mode` (off < shadow < enforce) |
| Ordered list | replaced whole | routing lanes, fallback chains |

**Org-lockable by default:**

- the model allow-list
- provider base URLs and endpoints
- the Jev floor
- budgets
- required gates
- telemetry and egress privacy (can only tighten)
- secret-scan and Jev fail-closed behaviour

**Overridable:** lane choices within the allowed models, T087's thresholds within org floors, concurrency up to the cap, and UI preferences.

**Distribution.**

- **Fetch.** `GET /v1/config/effective?project=&repository=` returns `{revision, layers, document, constraints, exp}` as an Ed25519-signed JWS. `ETag = revision`, and `If-None-Match` returns 304.
- **Refresh.** dkify fetches at session start, polls every 15–60 min, and also gets a `config.changed` SSE event and webhook.
- **Offline.** dkify uses the signed cached copy (marked stale). After `exp` (7 days) it forces locked keys to their safest values.
- **CI and sandboxes.** `require_fresh_config: true` makes them fail closed.
- **Visibility.** `dkify doctor` shows each key's source and any rejected override.

**Enforcement.** The server enforces what it controls on its own side, whatever the client does:

- models and budgets at the LiteLLM gateway and `UsageRecord`
- Jev at the decisions route

Client config stays advisory, as Claude Code's docs say of their own managed settings.

**Storage.** `config_layers` holds immutable versioned documents plus constraints per scope. `config_pointers` holds the active version, so rollback is a pointer move, and every move writes an `AuditEvent`. `RoutingPolicy` becomes the `routing` section of the org layer, and `PolicyPack` stays the gate-rules payload referenced by `slug@version`.

**Routes.**

| Route | Scope | Purpose |
| --- | --- | --- |
| `GET /v1/config/effective` | `dkos:config:read` | the effective document above |
| `POST /v1/config/layers/:scope/:id` | `dkos:config:write` | a new version, 422 naming each key that violates a parent constraint |
| `PUT /v1/config/pointers/:scope/:id` | `dkos:config:write` | activate a version or roll back |
| `POST /v1/config/effective:preview` | `dkos:config:read` | per-key `{value, source, reason}` |
| `GET /.well-known/dkos/config-keys` | public | the JWKS used for signing |

## Agent messaging

**Give every agent session and every project an inbox, with AgentMail's threads, labels and idempotency. Treat a mesh handoff as a tracked task in a thread, not a separate system.** dkify's only agent-to-agent channel today is project-addressed mesh handoffs. Its session names (`dkify namespace`) live only on the machine, and no issue proposes an inbox. So the design borrows from outside:

- **AgentMail:** inbox per agent, auto-threading, labels as state, two-tier idempotency, scoped keys.
- **Google A2A:** task state machine plus a message thread.
- **Claude Code's cross-session messaging:** the trust rules and loop throttles.

**Addresses**, always inside the caller's org:

- `agent:<name>`, one session, by its dkify namespace name
- `project:<project>`, a durable inbox that outlives sessions, and the default for handoffs
- `role:<project>/<role>`, fan-out to live sessions with that role

Mail to a finished session falls through to its project inbox, matching dkify's "done means spawn a new session" rule.

**Messages and handoffs.**

- A send starts a thread; a reply joins it.
- Message kinds: `note`, `question`, `handoff`, `handoff_update`, `system`. The body is markdown up to 32 KB. `data` is schema-validated JSON up to 16 KB. There are no binary attachments, only links to a PR, issue, run or artifact, resolved with the reader's own permissions.
- A `handoff` also creates a handoffs row with A2A states `submitted → accepted | rejected → working → input_required → completed | failed | canceled`.
- The existing mesh handoff routes become a compatibility view over this, so dkify's `mesh handoff`, `respond` and `close` keep working unchanged.

**Delivery** (at least once; clients dedupe by message id):

- The inbox table is the source of truth.
- Clients poll `GET /v1/agents/:addr/messages?after=<seq>`.
- SSE (`GET /v1/inbox/stream`, `Last-Event-ID`) is a wake-up hint on the existing stream infrastructure.
- Webhooks (`message.received`, `handoff.updated`, `message.expired`) go through the existing `WebhookEndpoint`.
- MCP exposes a subscribable `dkos://inbox/:addr` resource and tools (`send_message`, `reply`, `list_inbox`, `ack`, `create_handoff`).
- E2B sandboxes and CI poll, because nothing can reach them inbound.

**Safety.** An inbound message plus repo access plus push rights is the "lethal trifecta", so these rules are not optional.

1. **Untrusted by construction.** The server wraps every message in an envelope marked `untrusted` with the sender identity. dkify injects it as quoted data, never as a system prompt or user turn. A message can never approve, change config or permissions, or run a command.
2. **Handoffs act only through their typed `data`** and the receiving project's own gates. A handoff that would push or deploy needs a human to accept it (the web UI or MCP elicitation).
3. **No cross-org messaging.** Every table is RLS-scoped. Unknown and foreign addresses both return the same 404.
4. **Sender identity comes from the credential**, never the body. API keys can be bound to one agent or project.
5. **Secret scan and Unicode scrub before storing.** Bodies are scanned for secrets (reject or redact), and bidi and zero-width characters are stripped. Every send is audited.
6. **Loop and cost limits:**
   - 60 sends per minute and 1,000 per day per sender
   - 500 unread per recipient (then 429)
   - identical repeats within 60s dropped
   - at most 20 recipients per send
   - a hop limit of 8 on the causation chain
7. **Per-project inbound policy** of accept, hold or refuse, mirroring Claude Code's `crossSessionInbound`. Held messages wait for a human in the web UI and cost no tokens.

**Scopes:** `dkos:messages:send`, `dkos:messages:read`, `dkos:handoffs:write`, `dkos:agents:register`. **Retention:** 30 days for messages, org-configurable; handoffs keep audit retention. **Tables:** `agents`, `message_threads`, `messages` (with `seq` as the cursor), `message_recipients` (per-recipient state and labels), `handoffs`.

**Needs dkify work too:** an inbox command, envelope-safe injection, and syncing session names to the server. That is a new dkify issue, and it is not required for 3.0 enrolment.

## Capabilities

`GET /v1/capabilities` tells an enrolling dkify what this DK-OS speaks. dkify reads it once at `mesh enroll` and falls back to v1 behaviour on any failure. No `dk.capabilities.v1` schema file exists in dkify today, only client-side checks, so DK-OS proposes the schema and dkify vendors it back (the same brief-and-pin loop as brief 004).

```json
{
  "schema": "dk.capabilities.v1",
  "orgId": "<X-DKOS-Org slug>",
  "schemas": ["dk.run.sync.v2", "dk.graph.v1", "dk.stage-status.v1", "dk.mesh.v1", "dk.routing.v1"],
  "capabilities": {
    "runSyncFeature": true, "meshWrite": true, "fleetSessions": true,
    "routingPolicy": true, "modelKeys": true,
    "config": false, "messages": false,
    "taskPublication": false, "runSync": false
  }
}
```

- **`runSyncFeature`** turns on the run-sync `feature` section (#402), which T078 already stores.
- **`meshWrite`, `fleetSessions`, `routingPolicy`, `modelKeys`** are new flags. Each lets a dkify built before its route stay off it. dkify negotiates none of them today, so #372, #371 and #369 each read their own flag.
- **`config` and `messages`** start `false` and flip to `true` when those features ship, so a 3.0 dkify never calls them early.
- **`taskPublication` and `runSync` (v1) are false.** DK-OS takes only `dk.run.sync.v2` and has no `features/sync` route.
- **`orgId` is the slug**, because after #372 the slug is what dkify compares against. Today dkify compares it with the Clerk org id, so this ships together with #372.
- The `schemas` list comes from the vendored contract pin (`dkify-pin.json`), so it cannot claim a schema DK-OS has not pinned.

## Scope: what dkify 3.0 needs versus what comes after

**The 3.0 set is what #372 needs to enrol in one piece, plus W2's model key and W4's routing policy.** Config and messaging are valuable but have no dkify issue, so they follow 3.0 enrolment rather than blocking it.

| Item | When | Why |
| --- | --- | --- |
| Capabilities, mesh scopes, `dk.mesh.v1` vendored | 3.0 | the enrolment handshake. The schema is identical at our pin and on main, so neither pin moves |
| Mesh project, status, handoff, decision, digest routes | 3.0 | #372 |
| Fleet workspaces, agent sessions, heartbeats | 3.0 | #372 enrol step 4, and the `/fleet` page |
| Routing policy with ETag (T094) | 3.0 | #371. Already in Stage 4 |
| Workstation model keys | 3.0 | #369 |
| Dedicated dkify CLI Clerk client | 3.0 | #370. Config only, no code |
| Central config | after 3.0 | needs a new dkify issue for the client half |
| Agent messaging (inboxes, threads, A2A handoffs) | after 3.0 | needs a new dkify issue. The mesh handoff routes are designed to become its compatibility view |
| Mesh import and decision reconciliation | not planned | migration and Carbon-era repair only. This repository's mesh is `off` |
| Leased local workers, GitHub grants, feature publication, execution profiles | decide | Carbon-only today; see Decisions |

## Task breakdown and tests

**Six tasks cover the dkify 3.0 set, all in Stage 4, after T111 (shared idempotency service).** Config and messaging become their own later stage, and each gets an analyze pass before it runs.

| Task | Needs | Builds | Proven by |
| --- | --- | --- | --- |
| **T159** | T051, T078 | Scopes (`dkos:mesh:read/write`), `api-v1.md` rows, vendored `dk.mesh.v1`, `GET /v1/capabilities` | the capabilities document validates, `orgId` is the selected slug, and `schemas` equals the pin; the scope catalogue test passes |
| **T164** | T159 | Migration `0006_mesh`: five mesh tables, `agent_sessions`, and `workspaces.workspace_key`, all with RLS forced | whole-schema RLS test (36 tables); org B reads 0 mesh or session rows of org A |
| **T165** | T111, T164 | Mesh project and status routes: implicit project creation, `If-Match` revisions | first publish creates; a stale `If-Match` returns 409 with `currentRevision`; a replayed key returns the stored response |
| **T166** | T165 | Handoffs, responses, close, decisions, digest | filters honoured exactly; close is idempotent; a slug dedupes; digest counts match a fixture |
| **T167** | T164 | Fleet: workspaces, agent sessions, heartbeats, snapshot | the receipt carries 30/120s; `workspaceKey` is idempotent; liveness turns terminal after 120s without a heartbeat |
| **T168** | T086 | `POST /v1/orgs/:org/model-keys`: a LiteLLM virtual key under the org team, budgeted and revocable | the key works only against the gateway; it is refused as a provider key; its spend lands on the org |

**Real-client contract test** (in T166 and T167). This test drives dkify's actual `HttpBackend` and fleet session code against a local API, using the dkify wheel already built for the E2B template:

1. `mesh enroll`: repositories, projects, project PUT, workspace register, capabilities
2. publish, handoff, respond, close
3. decision, digest, and a heartbeat

It checks that dkify parses every response.

**Later stage: config and messaging.**

- **T169, central config:** layers, pointers, the signed effective document, preview.
- **T170–T172, messaging:** agents and inboxes; threads, delivery and SSE; handoffs as A2A tasks with the mesh compatibility view.

**Rollout.**

1. Ship the six 3.0 tasks with the Stage 4 PR.
2. Deploy to staging with your go.
3. Tell dkify-skeletor-install that the enrolment routes are live, which unblocks #372, #371 and #369.
4. T147 (enrol this repository) follows dkify's 3.0 release.

## Decisions for Nick

Each decision has a recommendation. Tick it, or comment with a different call. Anything left unticked when you sign off goes ahead as recommended.

**dkify 3.0 (blocks enrolment)**

- [ ] **Keep dkify's resource layout under `/v1/mesh/*` and `/v1/fleet/*`**, so #372 is a base-URL, header and auth change. Recommended.
- [ ] **Include fleet workspaces, sessions and heartbeats in 3.0.** Enrolment needs the receipt. Recommended.
- [ ] **Add `POST /v1/orgs/:org/model-keys` for workstation gateway egress** (#369). The alternative is a gateway that accepts the Clerk token. Recommended: model keys.
- [ ] **Register a dedicated dkify CLI Clerk OAuth client**, instead of the gladys connector id. Recommended.
- [ ] **One scope pair for mesh and fleet** (`dkos:mesh:read/write`). Recommended.
- [ ] **Offset pagination and bare-array lists on mesh and fleet**, as a documented exception to signed cursors. Recommended.
- [ ] **Implicit project creation** when a status or handoff arrives before its project. Recommended.
- [ ] **Per-feature capability flags** (`meshWrite`, `fleetSessions`, `routingPolicy`, `modelKeys`, later `config` and `messages`). Recommended.
- [ ] **Split into T159 and T164–T168, all in Stage 4.** Recommended.

**Carbon-only surfaces**

- [ ] **Retire leased local workers** (`fleet/workers/*`) from the DK-OS path. Runs execute in E2B. Recommended: retire, and record it on #90.
- [ ] **GitHub repository grants** (`dkify auth github`). Recommended: retire from dkify. DK-OS mints run tokens itself (T067) and has no workstation need yet.
- [ ] **Feature publication and execution profiles.** Recommended: retire. The run-sync `feature` section and DK-OS Workflows cover them.

**After 3.0**

- [ ] **Build central config** as layered, org-lockable documents served signed with an ETag, extending T094's routing policy. Recommended: yes, as T169, with a new dkify issue.
- [ ] **Build agent messaging** as AgentMail-style inboxes with A2A handoffs, with the mesh handoff routes as the compatibility view. Recommended: yes, as T170–T172, with a new dkify issue.
- [ ] **Messaging safety defaults:** untrusted envelopes, human acceptance for push or deploy handoffs, no cross-org messaging, and the listed rate limits. Recommended as written.
- [ ] **Accept duplicate handoff responses** on a dkify retry for now, and ask dkify to persist response keys. Recommended.
