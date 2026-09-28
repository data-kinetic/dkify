# DK-OS v3 ↔ dkify: what the control plane needs, and what `dkify-ops` must carry

Research date 2026-09-28. dkify `main` @ 278cdc29 (version 3.0.0rc4). DK-OS snapshot is `a1b59f53`, as described in `_research/unify/DK-OS-v3.md`.
Sources: DK-OS-v3.md/.json, fixtures/contracts/dkos-*/v1.json, schemas/, src/dkify/{dkos,operational_sync,run_sync,enrollment,fleet*,auth*,oauth,credential_store,task_sync,runs_cli}.py, mesh/, execution/, telemetry/, ledger/store.py, deploy/dkify/Dockerfile, .github/workflows/build-runner.yaml (HEAD), .dk/specs/010-runtime-split/contracts/runner.md, .dk/scripts/check-frozen-schemas.py, templates/scaffold/github-ci.yml, .claude/hooks/*.

---

## 1. What DK-OS v3 is

DK-OS v3 is a NestJS API and a Next.js app, and it supersedes Carbon as the control plane (#372). It has these server-side responsibilities:

- **Identity and tenancy.** It uses Clerk-backed sessions and org API keys (`dkos_<prefix>_<secret>`). The org is selected by the `X-DKOS-Org: <slug>` header, never by a path segment. `GET /v1/session` returns `selected_org` and `memberships[]`, each with `{slug, clerk_org_id}`.
- **Catalog.** It holds projects, and repositories inside each project. A repository is a GitHub installation, and there is no org-wide repository list.
- **Mesh.** It stores project status, handoffs, decisions and a digest under `/v1/mesh/*`.
- **Fleet.** It keeps workspaces, agent sessions and heartbeats under `/v1/fleet/*`.
- **Run ingest.** `POST /v1/run-sync` is served by `run-sync.controller.ts`, requires scope `dkos:runs:write`, and uses `@ContractBody('dk.run.sync.v2')`. Redaction happens server-side (`redact.ts`).
- **Hosted execution.** It uses E2B templates plus a placement provider. The sandbox runs `python -m dkify.execution prepare|run`, pinned by `infra/e2b/runner-manifest.json` and `packages/contracts/dkify/dkify-pin.json`. Per-run event/result ingest goes through `DK_EVENTS_URL`, `DK_RESULT_URL` and `DK_EVENTS_TOKEN`. The sandbox env allowlist is `packages/sandbox/src/env.ts`, with ten variables and a per-run LiteLLM key.
- **Capabilities.** `GET /v1/capabilities` returns `dk.capabilities.v1` with `schemas[]` and `capabilities.{runSync (v1)=false, runSyncFeature=true, taskPublication}`.
- **Governance (planned).** Central config (#419) will carry marketplace sources, pins and lane ceilings. DK-OS will serve `dk.routing.v1` to enrolled checkouts (FR-055).

### Wire DK-OS expects from the dkify client

Every request carries:

- `Authorization: Bearer <token>`, added with `add_unredirected_header` and never logged.
- `User-Agent: dkify/<version>`. The edge 401s Python's default urllib User-Agent.
- `Accept: application/json`.
- `X-DKOS-Org: <slug>` on everything except the slug-discovery `GET /v1/session`. An org API key needs the header there too.
- `Idempotency-Key` on writes. It is a uuid, or `sha256:<64hex>`, or for run-sync the envelope's `mutation_id`.
- `If-Match` for optimistic concurrency on mesh status and handoff close.

| Surface | Calls | Pinned by | Frozen? |
|---|---|---|---|
| Session / slug | `GET /v1/session` (once per process, 15-min positive-only memo) | run-sync fixture step 1 | fixture |
| Enrollment | `GET /v1/projects?limit=200` (cursor paging), `GET /v1/projects/:id/repositories`, `PUT /v1/mesh/projects/:name`, `POST /v1/fleet/workspaces` → `dk.workspace.receipt.v1`, `GET /v1/capabilities` | enrollment.py, tests/test_enrollment.py | no fixture of its own |
| Mesh | 20 interactions. `GET/PUT /v1/mesh/projects[/:name[/status]]`, `POST/GET /v1/mesh/handoffs[/:id[/responses\|/close]]`, `POST/GET /v1/mesh/decisions`, `GET /v1/mesh/digest`. 401/403/503 behaviour; the offline write queue drains with its first key | `fixtures/contracts/dkos-mesh-client/v1.json` (impl `dkify.mesh.backends.http.HttpBackend`); DK-OS `apps/api/test/mesh/dkify-client.contract.test.ts` | yes (fixture) |
| Run sync | `POST /v1/run-sync`, body `dk.run.sync.v2` as RFC 8785 bytes, `Idempotency-Key = mutation_id`. 200 → accepted (a replay counts); 503/0 → stays pending, re-sent with the same key; 409 → `conflicted`, never retried; 400 → `rejected`, never auto-retried; 403 → stop the org this pass. Legacy v1 rows drain as v2 under their first key | `fixtures/contracts/dkos-run-sync/v1.json` (impl `dkify.operational_sync.sync`) | yes |
| Fleet liveness | `POST /v1/fleet/workspaces`, `POST /v1/fleet/agent-sessions`, `POST /v1/fleet/agent-sessions/:id/heartbeat` | fleet_session.py | no fixture |
| Execution worker | stdin/file `dk.execution.v2` in; stdout `dk.execution.event.v2` rows plus one `dk.execution.result.v2`; optional POST to `DK_EVENTS_URL` (1–100 events per batch) and `DK_RESULT_URL` with `DK_EVENTS_TOKEN` | schemas + `tests/test_execution_*` | `dk.execution.v2` frozen (sha256 in `check-frozen-schemas.py`) |

**Frozen by sha256 ([FROZN]):** `dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2` and `dk.routing.v1`. `dk.execution.v1` and `dk.run.sync.v1` are frozen by policy: v1 command IDs are fixed, and new commands reach the wire only through v2.

**Also consumed by DK-OS (not frozen by hash):** `dk.graph.v1` and `dk.stage-status.v1`, which ride inside the run-sync `feature` section (#400) and feed DK-OS's Feature upsert. The section is sent only when enrollment captured `runSyncFeature: true`. `dk.task-sequence.v2` is used by `feature publish`, but through Carbon's `/orgs/:org/` path.

**Limit on `dk.execution.v2`:** the `command` enum covers only `dk-clarify`, `dk-implement`, `dk-plan`, `dk-specify` and `dk-tasks`. `runner` is `{version, pin}`, where `pin` equals `/opt/dkify/runner-pin` = `git:<40sha>`.

### Pinned image / CI

- **Image.** `ghcr.io/data-kinetic/dkify:<40-char sha>`, built by `deploy/dkify/Dockerfile` on every main commit, Trivy-scanned, with no moving tag. It is both a CLI and a wheel depot (`/dkify/dist/*.whl`). It seals `/opt/dkify/runner-pin` and `/opt/dkify/commands-digest.txt`.
- **Worker checks.** `verify_checkout` refuses to run unless all of these hold:
  - `importlib.metadata.version('dkify') == request.runner.version`
  - the pin matches
  - the checkout HEAD equals `sourceRevision` and the tree is clean
  - the command body is the wheel's (digest equals the trusted digest) or is tracked in the checkout
  - `.dk/gates.yaml` is tracked
  - refinement preconditions pass (spec.md exists; a `## Clarifications` heading exists before plan/tasks)
- **DK-OS CI (plan Stage 1).** `scripts/ci/install-dkify.sh` pulls the image, runs `docker cp` on `/dkify/dist/.`, runs `pip install *.whl`, then `dkify --version`, `dkify check`, and `dkify tag check --severity error`. The pin is `abe65074…` (3.0.0rc3), recorded in `.github/dkify-image.txt`.
- **E2B pin today.** DK-OS's E2B runner is still pinned to 2.5.1 (`8b2f369`), not rc3. DK-OS's own ci.yaml also hardcodes `52d5359` (DKOS-14), so there are three pins that disagree today.

### Hard dependency vs aspirational

**Hard (DK-OS breaks, or its plan fails, if these change):**

1. The hosted runner CLI: `python -m dkify.execution prepare --request … --root …` and `run …`, plus `serve` for ARC. `e2b-provider.ts` runs these verbatim.
2. `dk.execution.v2`, `.result.v2` and `.event.v2` bytes, and the `DK_EVENTS_URL`/`DK_RESULT_URL`/`DK_EVENTS_TOKEN` env contract.
3. The image layout: `/dkify/dist/*.whl` (exactly one wheel), `/opt/dkify/runner-pin`, `/opt/dkify/commands-digest.txt`, and a `dkify` binary on PATH with git, make and bash available.
4. The CLI verbs DK-OS CI runs from that image: `dkify --version`, `dkify check`, `dkify tag check` with `--severity`, `--changed`, `--tag`, `--json`, `--lint` and `--quiet`, plus `dkify tag list` (non-zero on a tag with no `enforce[]`), and `dkify upgrade --check` ("Up to date", seeded-deleted respected).
5. The mesh wire (the fixture) and the DK-OS contract test that drives `HttpBackend` through a Python driver (`DKIFY_PYTHON`).
6. The `.dk/` repo contract files that DK-OS lints: `.dk/manifest.json` (every generated path plus `dkify_version`), `.dk/tags.yaml` (the `dk.tags.v1` enforce kinds `grep`, `command`, `file_exists` and `manual`), `.dk/models.yaml` lanes (fast/docs/mid/premium/judge), `stage-status.md` shape, and `.dk/gates.yaml`.

**Committed but not yet consumed by DK-OS CI (Stage 10 pending):** run sync to `/v1/run-sync`. The client is done on dkify main (#480, #481, after rc3). DK-OS still pins 2.5.1 and uses the B121 path-rewriting adapter, and its contract suite skips silently.

**Aspirational or Carbon-only (not a DK-OS dependency today):**

- Telemetry: `POST /orgs/:orgId/harness/runs`, `/orgs/:orgId/runs/sync` v1 in `telemetry/exporter.py:172` and `flush.py:147`, the `/orgs/:id/capabilities` probe, and OTLP `/v1/traces`. DK-OS has `telemetry.enabled: false`, and these are Carbon routes.
- `dkify runs submit`, which calls `POST /orgs/:org/runs/dispatch` (Carbon). DK-OS does not expose this path.
- `task_sync` and `feature publish` (Carbon `/orgs/:org/…`).
- The Carbon fallback in `fleet_session.py:96`.
- Routing served by DK-OS (FR-055): there is no client code.
- Central config (#419) and the marketplace mirror.
- Execution contract v3 (field guide).

---

## 2. `dkify-ops`: the minimal function set for DK-OS parity

| # | Function | Contract to honour byte-for-byte | Current modules (LOC) |
|---|---|---|---|
| O1 | **HTTP client core**: base `{api_base}/v1/…`, the header set above, a bearer that never leaves headers, `(0, None)` on a network error, and the flat `{error, reason}` error body | dkos-mesh-client and dkos-run-sync fixtures (headers, redaction) | `dkos.py` 238 |
| O2 | **Credentials and slug**: `~/.dk/credentials.json` (0600) or the keyring; env `DK_API_TOKEN`, `DK_API_BASE`, `DK_ORG_ID`, `DK_PROFILE`, `DK_ORG_SLUG`, `DK_CREDENTIALS`; fail-closed slug confirmation through `/v1/session`; OAuth login | fixture `GET /v1/session` exchange; slug never sent unconfirmed | `auth.py` 518, `auth_cli.py` 455, `oauth.py` 420, `credential_store.py` 97 (1,490). Carbon profile bits can drop |
| O3 | **Enrollment**: resolve repository, then `PUT` mesh project, then `POST` fleet workspace, then capabilities → binding `{profile, org_id, org_slug, api_base, repository_id, project_id, workspace_key, workspace_id, tag, state, run_sync}`. The binding is checkout-local | `dk.workspace.receipt.v1` receipt checks; `runSyncFeature` capture | `enrollment.py` 228 (+ `fleet_session._remember/_workspace_key` helpers) |
| O4 | **Mesh HTTP backend** with an offline write queue and If-Match | `fixtures/contracts/dkos-mesh-client/v1.json` (20 interactions, 5 "notSent") | `mesh/` 3,522 total; http.py 625. A DK-OS-only ops package needs http plus records, base and cli (about 1.9k). git, sqlite and local backends are optional |
| O5 | **Run sync**: project a local run to `dk.run.v2`, wrap it in `dk.run.sync.v2` (RFC 8785, `content_hash` over `run`, `mutation_id` = uuid5 over endpoint+run+feature), keep a durable queue with states pending/accepted/conflicted/rejected/unconfirmed/stranded/discarded, and provide `runs sync [--retry\|--discard]` | `dk.run.sync.v2`, `dk.run.v2` (FROZN), and the dkos-run-sync fixture (12 interactions) | `run_sync.py` 270, `operational_sync.py` 441, `feature_sync.py` 270 (feature section: `dk.graph.v1`, `dk.stage-status.v1`) |
| O6 | **Fleet liveness**: workspace and agent-session register, and heartbeat | DK-OS fleet routes (no fixture, so write one) | `fleet_session.py` 232. `fleet.py` 794 and `fleet_cli.py` 321 are the operator dashboard and are optional |
| O7 | **Execution worker**: `python -m dkify.execution prepare\|run\|serve`, the ARC HTTP server, the poster, limits and the process guard | `dk.execution.v1/v2`, `.result.v2`, `.event.v2`, runner.md wire (201/200/409/429/507), image layout | `execution/` 2,558, **but it transitively needs** `pipeline.implement`, `runtime.invoke.run_headless`, `pipeline.gates`, `pipeline.refinement`, `ledger`, `store`, `command_bodies`, `pin` and `attribution`. That is the whole headless engine |
| O8 | **Runner image build**: Dockerfile, stamp-build, commands digest, SHA tagging | image layout (item 3 above) | `deploy/dkify/Dockerfile`, `scripts/stamp-build.py`, `scripts/build-release.py`, `build-runner.yaml` |

Not needed for DK-OS parity: `telemetry/` (2,840, Carbon), `task_sync.py`, `runs_cli.py` dispatch, `project`/`repository` Carbon CLIs, services, distributor/dkd.

### The seam the lightweight core must keep

Today `Ledger.save()` in `ledger/store.py:80` writes SQLite, then `run.json`, then `index.jsonl`, and then calls `operational_sync.enqueue` and the telemetry exporter inline. In the new core, all network and queueing leaves core. Core only emits.

**Core (always, offline) writes an append-only `.dk/runs/events.jsonl`.** There is one line per run state change, written with `O_APPEND` and one `write()` per line (PIPE_BUF-safe under about 4 KB), and it is gitignored. Each line is a dk.run.v2-compatible record plus envelope fields:

```
{"schema":"dk.run.v2","run_id":…,"revision":N,"command":"dk-implement","kind":…,"outcome":…,
 "dry_run":…,"attempt":…,"started_at":…,"ended_at":…,"feature":…,"task_id":…,"agent":…,
 "model_alias":…,"model_id":…,"source_revision":<git HEAD>,"commit_sha":…,"turns":…,
 "tokens":{…},"cost_estimate_usd":…,"files_touched_count":…,"gates":[{name,status,…}],
 "result_channel":…,"parent_run_id":…,"_owner":<app-harness stamp for FR-029 withholding>}
```

Rules for the seam:

- Write only whitelist fields that `dk.run.v2` already has. No transcripts, paths or prompts. That way ops projects without guessing, and the privacy boundary stays at emission time.
- `revision` increases monotonically per `run_id`. The last line for a `run_id` wins, so ops can derive the terminal record: `ended_at != null` and `dry_run == false`.
- Core keeps a human-readable `.dk/runs/<id>/run.json` if it wants to, but `events.jsonl` is the contract ops reads.
- Core also writes `source_revision` and `feature`/`task_id`, because ops derives the `feature` section from `.dk/specs/<feature>/` at sync time. Core does not need the graph.
- Ops keeps its own cursor and queue (`.dk/ops/sync.sqlite`: byte offset plus the existing `operational_run_sync` table). Ops triggers sync in three ways: `dkify-ops runs sync`, a SessionEnd/Stop hook that ops installs when enrolled, or a CI step.
- Freeze this line format as `dk.run.v2` + `revision` and add a fixture, so core and ops cannot drift. `repository_id`, `workspace_id` and `agent_session_id` are left null by core and filled by ops from the binding at projection time.

Other seams core must keep:

- **Command bodies in the wheel with a stable digest.** The worker's `DK_TRUSTED_COMMANDS_DIGEST` check depends on it.
- **`.dk/gates.yaml` loadable by ops.** The worker runs selected gates. Either keep the schema, or ops pins its own loader.
- **`.dk/config.yaml` `mesh.org_slug` / `ops:` block.** Core must preserve unknown blocks and must not strip them.

---

## 3. The compatibility surface the new core must keep (DK-OS-v3.md dependencies on dkify)

| DK-OS item | What it assumes about dkify | Current state on dkify main |
|---|---|---|
| BL-HOOK-01, D-1, BL-HOOK-11 | `.claude/hooks/plan-before-edit.sh` **exits 2** on block with "BLOCKED" on stderr. spec.md, plan.md and clarify output are exempt. It is scoped to the active feature. Hooks read stdin JSON `{tool_name, tool_input.file_path}` | Still exits 1 (lines 72, 116). Not done |
| D-2 | settings.json PreToolUse matcher `Edit\|Write\|MultiEdit` | check |
| BL-HOOK-03, D-1 | `tag-check.sh` runs `dkify tag check --changed --severity error` (current also has `--quiet`). It **exits 2** on a failure with "BLOCKED by a principle tag", and **exits 2 with "dkify not installed"** when absent. The message says fix it or change the tag, never switch it off | Exits 0 when absent, 1 on block. Not done |
| BL-HOOK-04 | SessionStart `session-name.sh` calls `dkify namespace resolve` and `dkify namespace record spawn`, and appends to `~/.dk/sessions.jsonl` | The rebuild plan's D6 moves `namespace` to ops. **This conflicts** with a "met" DK-OS item |
| BL-HOOK-05 | SessionEnd `session-end.sh` calls `dkify namespace session-end --ref <session_id>` | Same D6 conflict |
| BL-HOOK-02, D-12 | `cross-repo-edit.sh` calls `dkify namespace owns`; the warning should reach the model | Unverified |
| BL-HOOK-10 | each hook header has a LIMIT/"cannot"/"does not" line | partial |
| BL-CI-G-17, -18 | the tag loader refuses a tag without `enforce[]` (`dkify tag list` non-zero); a manual leg reports `skip` in `tag check --tag X --json` | met in the current core |
| BL-CI-G-19, -21 | `dkify tag check --severity error\|warn [--tag X]` exits non-zero on failure. It must never exit 0 on a missing tool | ok |
| D-3 | the scaffold CI template installs from the pinned image and fails on a missing tool **and on exit 2** | `templates/scaffold/github-ci.yml:57-65` still exits 0 on a missing dkify **and treats `tag check` exit 2 ("no runnable checks") as success**. Exit 2 means "no checks" in the CLI but "block" in hooks, so pick distinct codes |
| D-4 | `.dk/make/suites.mk` fails `make test` when 0 suites are registered, plus a `DK_TEST_DELEGATE` knob | The rebuild plan (S4) deletes per-project make/venv. DK-OS Stage 9 depends on it, so provide a migration or a delegate equivalent |
| D-5 | tags.md/tags.yaml templates: schema spelled `dk.tags.v1`, SPEND `scored` | template |
| D-6 | `dkify attribution check --range a..b` plus a generated commit-msg hook | not shipped |
| D-7 | `dkify tag check --format github` → `::error file=…,line=…,title=[TAG]::msg — fix: …` plus a step summary | not shipped. Stopgap: `--json` piped to their script, so keep the `--json` shape stable |
| BL-WORK-02/-03/-04 (met, "dkify-side") | `dkify implement begin/status`, the refinement certificate (`RefinementRequired`), and `dk-auto` phases as separate processes | The rebuild plan moves headless runners to ops and makes implement agent-native. DK-OS lessons reference these verbs |
| BL-WORK-16 | lanes fast/docs/mid/premium/judge; pre-3.0 `[model:opus]` markers resolve and are never rewritten | keep the resolver |
| BL-WORK-19, D-6 | author `Dkify by Data Kinetic <dkify@datakinetic.com>`; the trailer block; engine merge commits carry the bot author (implement.py:1980, swarm.py:407) | keep `.dk/memory/attribution.md` as the source of truth |
| BL-REPO-19, BL-REPO-20, Stage 7/8 | `.dk/manifest.json` lists every generated path plus `dkify_version`; `dkify upgrade --check` prints "Up to date"; seeded-deleted files are respected (refresh.py:213) | The rebuild renames `upgrade`→`sync`. DK-OS exit gates quote `dkify upgrade --check` and `dkify check` |
| BL-REPO-22 | the gitignore set: `.dk/telemetry/`, `.dk/runs/`, `.dk/dkify.sqlite*`, `.dk/.venv/`, `.dk/.upgrade-backup/` | keep, and add `.dk/ops/` |
| Stage 1, BL-CI-G-07 | the image `ghcr.io/data-kinetic/dkify:<sha>` with `/dkify/dist/*.whl` installs a working `dkify` with `check` and `tag check` | keep the image recipe |

---

## 4. Risks and a compatibility strategy

### Risks

1. **The rc3 runner image is frozen in time, but DK-OS keeps upgrading its scaffold.** DK-OS Stage 1 pins `abe65074` (rc3) for CI tags, and Stage 10 re-pins the E2B runner to the W5 release. If v3 core drops `dkify.execution`, then:
   - DK-OS can never move the runner past the last monolith SHA.
   - Any fix (the #480 run sync, or poster #487) requires a monolith release.
   - `verify_checkout` requires `importlib.metadata.version('dkify') == runner.version`. If the runner becomes `dkify-ops`, that distribution name changes and every `dk.execution.v2` request DK-OS builds (`runner.version`) needs a new meaning.
2. **Scaffold drift under the old runner.** The worker checks that command bodies are wheel bytes with a trusted digest, or bytes tracked in the checkout. It also checks tracked `.dk/gates.yaml`, `## Clarifications` in spec.md, and refinement artifacts. A v3 core that moves bodies to `~/.dk/share`, drops `.dk/gates.yaml`, or changes the spec layout breaks the rc3 worker on repos scaffolded by v3. This is the sharpest edge: **DK-OS's repos will be scaffolded by v3 but executed by rc3.**
3. **CLI verbs in DK-OS's CI and exit gates.** These are `dkify check`, `dkify tag check …`, `dkify tag list`, `dkify upgrade --check`, `dkify namespace …`, `dkify implement begin/status`, and `python -m dkify.execution`. The rebuild's renames and moves (upgrade→sync; namespace and headless implement → ops) break stages 1, 7, 8 and 9 and the hook selftests.
4. **Hook exit-code semantics.** DK-OS will ship a selftest that fails unless the hooks exit 2. The rebuild must land D-1 and must not reintroduce exit 0 when dkify is missing for the tag hook.
5. **Frozen schemas silently re-owned.** If `schemas/` and `check-frozen-schemas.py` go to ops but core still emits run records, a core change to a field such as `outcome` or `gates` breaks `dk.run.v2` projection without any core test failing.
6. **Two client families.** Carbon `/orgs/…` code remains in telemetry, task_sync, runs dispatch and the fleet fallback. Porting it into ops by accident adds dead surface and confuses the contract tests.
7. **Pin sprawl in DK-OS** (three disagreeing SHAs today). A split into core and ops doubles the number of pins DK-OS must keep in agreement.

### Recommended strategy

- **A. Treat rc3 as a sustained LTS runner line, not a frozen artifact.** Cut `release/3.0` from `abe65074` (or better, from the #481 commit, which carries the W5 client DK-OS Stage 10 asked for). Backport only wire and security fixes, and keep publishing `ghcr.io/data-kinetic/dkify:<sha>` from that branch until DK-OS re-pins to an ops-based runner. Document the pin DK-OS should use (#481+, not abe65074) and tell DK-OS.
- **B. `dkify-ops` provides the same entry points.** It ships the `dkify.execution` module path (a namespace package or a shim module), so `python -m dkify.execution prepare|run|serve` keeps working. It reads `runner.version` as the ops version and `runner.pin` as `git:<ops sha>`. Make that a `dk.execution.v3` change (additive, new file), and leave v2 frozen. The ops image keeps the `/dkify/dist/*.whl` depot and also carries the core wheel, so `dkify check` and `dkify tag check` still work in DK-OS CI from one image.
- **C. The core CLI keeps compatibility aliases for one major version:**
  - `upgrade` and `upgrade --check` stay as aliases of `sync`/`sync --check`, and still print "Up to date".
  - `check`, `tag check`, `tag list` and `--version` keep their flags and `--json` shape.
  - `namespace resolve|record|session-end|owns` stays in core, or core hooks degrade by exiting 0 with a stated LIMIT line. Either way, reconcile D6 with DK-OS BL-HOOK-04/05, which are marked met today.
  - Give `tag check` distinct codes: 0 pass, 1 violation, 3 no runnable checks. Hooks map a violation or a missing tool to 2.
- **D. Pin the core↔ops seam with a fixture.** Add `fixtures/contracts/dk-run-events/v1.json` for the `.dk/runs/events.jsonl` line format. Keep the [FROZN] sha256 check in **core**, because core emits the records; ops only projects them.
- **E. Keep the repo contract files that the rc3 worker and DK-OS lints read.** Keep `.dk/gates.yaml`, `.dk/specs/<f>/{spec,plan,tasks,stage-status}.md`, `.dk/manifest.json` with `dkify_version`, `.dk/tags.yaml` `dk.tags.v1`, `.dk/models.yaml` lanes and `.dk/memory/attribution.md`. Add a golden-scaffold test that runs the rc3 image's `verify_checkout` against a freshly v3-scaffolded repo in CI (a cross-version test). S7 migration must not move `.dk/gates.yaml` or command overrides out of the tracked checkout.
- **F. Ship D-1, D-2, D-4 (or equivalent), D-6 and D-7 in the first v3 core release.** These are what DK-OS Stages 8 and 9 are waiting on. Do not make DK-OS adopt a harness rewrite to get them. Put them in the LTS line too if v3 slips.
- **G. Drop Carbon-only code at the extraction** (telemetry exporter and harness-runs, task_sync, runs dispatch, the fleet Carbon fallback). Record in ops' README that DK-OS is the only control plane.
