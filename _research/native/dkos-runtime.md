# DK-OS hosted runtime on E2B + OpenHands SDK — research and proposed contract

Researched 2026-09-28. Owner direction: "for DK-OS we build the full run-time using OpenHands SDK as the
base E2B image so that it can take a plan -> spec -> PR". Local dkify core stays lightweight (native
skills/hooks + stdlib reporting CLI). Read with `openhands.md` (SDK facts, v1.49.6) and `dkos.md`
(current DK-OS wire).

Sources: docs.e2b.dev (pages pulled as raw `.md` via https://docs.e2b.dev/llms.txt), e2b.dev/pricing,
docs.openhands.dev (llms.txt), github.com/OpenHands/software-agent-sdk @ main (source read via `gh api`),
ghcr.io registry API, docs.github.com, dkify `src/dkify/execution/*`, `deploy/dkify/Dockerfile`,
`schemas/dk.execution*.v2.json`. **Unverified** = not seen in docs/source.

---

## 1. E2B facts that shape the design

### 1.1 Templates (build system)

- **New Template SDK is the build system** (JS/TS + Python). Fluent builder, built remotely:
  `Template().fromImage('ghcr.io/…@sha256:…', creds?)`, `.fromDockerfile(pathOrContent)`,
  `.fromTemplate()`, `.aptInstall/.pipInstall/.npmInstall/.gitClone/.runCmd/.copy/.setEnvs/.setUser/.setWorkdir`,
  `.setStartCmd(cmd, readyCmd)`, `.setReadyCmd(readyCmd)`; `await Template.build(t, 'name', {cpuCount, memoryMB, onBuildLogs})`,
  `buildInBackground` + `getBuildStatus`. https://docs.e2b.dev/template/quickstart.md,
  https://docs.e2b.dev/template/base-image.md, https://docs.e2b.dev/sdk-reference/js-sdk/v2.51.0/template.md
- **Legacy `e2b.Dockerfile` + `e2b.toml` + `e2b template build`**: superseded. CLI v2.20 has
  `e2b template create <name> -d Dockerfile --cmd --ready-cmd --cpu-count --memory-mb` (reads `e2b.Dockerfile`
  or `Dockerfile`), and `e2b template migrate` converts e2b.Dockerfile/e2b.toml to the Template SDK; `--config e2b.toml`
  flags are marked deprecated. https://docs.e2b.dev/sdk-reference/cli/v2.20.0/template.md
- **Private registries** (generic, GCP AR, AWS ECR) supported for the base image → a private
  `ghcr.io/data-kinetic/*` image works. https://docs.e2b.dev/template/private-registries.md
- Base image must have `/etc/os-release` (Debian/Ubuntu/Fedora/RHEL/Arch/Alpine; not distroless/scratch).
  Default user `user`, workdir `/home/user` (not root). Kernel 6.1 LTS fixed at build time.
  https://docs.e2b.dev/template/user-and-workdir.md, https://docs.e2b.dev/template/how-it-works.md
- **Tags/versioning**: `name:tag` (default tag `default`), multiple tags per build, `name:<build_id>` to pin an exact
  build, promote by assigning tags. → DK-OS can pin `dkos-runtime:<dkify-sha>`. https://docs.e2b.dev/template/tags.md
- **Start command runs once at build time and is snapshotted** (process already running on create; ~80 ms load).
  Env passed to `Sandbox.create({envs})` is **not** visible to it. Consequence: anything needing per-run secrets
  (agent-server session key, LLM key) must be started after create with `commands.run(..., {background:true, envs})`,
  or its key is baked into the template and shared by every sandbox. https://docs.e2b.dev/template/start-ready-command.md
- **Limits**: build ≤1 h, 20 concurrent builds; Hobby 8 vCPU / 8 GiB / **10 GiB disk**, Pro 8+ vCPU / 8+ GiB /
  **20+ GiB disk**. Default sandbox from `base` = 2 vCPU/512 MiB; CLI default 2 vCPU/1024 MiB; set per template at build.
  `minFreeDiskMb` requests headroom. https://docs.e2b.dev/billing.md, https://docs.e2b.dev/template/build.md
- Image size data point: `ghcr.io/openhands/agent-server:latest-python` amd64 = **1.20 GB compressed, 21 layers**
  (measured via registry API) — includes Chromium/VSCode/Docker extras; fits in 20 GiB but eats Hobby disk.
  The SDK Dockerfile has `*-minimal` targets (`source-minimal`, `binary-minimal`, `base-image-minimal`) without
  browser/VSCode; whether a minimal tag is published is **unverified** (tag list has ~30k sha-style tags; only
  `latest-python|java|golang` found as moving tags).

### 1.2 Lifecycle, persistence, timeouts

- `Sandbox.create({template, timeoutMs, envs, metadata, network, lifecycle, allowInternetAccess})`;
  `setTimeout`, `getInfo`, `kill`, `Sandbox.connect(id)` (resumes if paused). JS timeout in **ms**, Python in **s**.
  https://docs.e2b.dev/sandbox.md, https://docs.e2b.dev/sdk-reference/js-sdk/v2.51.0/sandbox.md
- **Max continuous runtime**: Hobby 1 h, Pro 24 h; pause/resume resets the window.
- **Pause/resume**: full memory + FS + processes; ~4 s/GiB RAM to pause, ~1 s resume; paused kept **indefinitely**;
  `keepMemory:false` = FS-only (reboots). `lifecycle: {onTimeout: 'pause', autoResume: true}`; auto-resume on
  SDK calls or HTTP to a port; ≥5-min timeout after auto-resume. https://docs.e2b.dev/sandbox/persistence.md,
  https://docs.e2b.dev/sandbox/auto-resume.md
- **Snapshots / fork**: point-in-time capture (FS+memory) and spawn N sandboxes from it — usable for "fan out
  a wave from a prepared checkout". https://docs.e2b.dev/sandbox/snapshots.md, https://docs.e2b.dev/sandbox/fork.md
- **Lifecycle webhooks** (`sandbox.lifecycle.killed|paused|…`, `kill_reason` = request|timeout|admin|orphaned…,
  `execution_time`, signed `e2b-signature`) → DK-OS can detect a dead sandbox without polling.
  https://docs.e2b.dev/sandbox/lifecycle-events-webhooks.md
- Volumes (persistent, mountable across sandboxes) exist — option for a shared package cache. https://docs.e2b.dev/volumes.md

### 1.3 Networking

- **Inbound**: every port has `https://<port>-<sandboxId>.e2b.app` via `sandbox.getHost(port)`. Public by default;
  `network: {allowPublicTraffic: false}` requires header `e2b-traffic-access-token: sandbox.trafficAccessToken`
  (else 403). → **Yes, DK-OS can reach an agent-server port**, gated by that token + the server's own
  `X-Session-API-Key`. https://docs.e2b.dev/network/public-url.md, https://docs.e2b.dev/network/restrict-public-access.md
- **Egress**: on by default. `allowInternetAccess:false`, or `network: {denyOut: ({allTraffic}) => [allTraffic], allowOut: [ip|cidr|domain|*.wildcard]}`;
  allow beats deny; **domain rules only on 80/443** (so git-over-ssh is blocked); DNS 8.8.8.8 auto-allowed;
  `updateNetwork` at runtime (replaces). Private/link-local ranges always blocked. BYOP SOCKS5 proxy option.
  https://docs.e2b.dev/network/internet-access.md, https://docs.e2b.dev/network/byop.md
- **Per-host request transforms**: egress proxy injects headers on matching HTTPS requests outside the guest.

### 1.4 Secrets, env, git credentials

- `envs` on create (global) or per `commands.run`; visible to every process in the VM ("not private in the OS").
  `E2B_SANDBOX_ID` etc. provided. https://docs.e2b.dev/sandbox/environment-variables.md
- **E2B Secrets (private beta)**: store value in E2B, reference with `Secret.fill('name')` in a network-rule
  header transform; the proxy injects it **outside the sandbox**, so the agent never sees the value; rotation
  without restart; ≤100 secrets/project, 64 KiB each; unresolved refs silently drop the header.
  https://docs.e2b.dev/secrets.md, https://docs.e2b.dev/secrets/inject.md, https://docs.e2b.dev/secrets/limits.md
- **Workload identity (private beta)**: per-sandbox short-lived JWT-SVID tokens with audience, injectable via
  transforms (e.g. DK-OS verifies a JWT instead of a static `DK_EVENTS_TOKEN`). https://docs.e2b.dev/iam/workload-identity.md
- **Git**: `sandbox.git.clone/push/pull` with inline `username/password` (stripped from remote after clone by default);
  `dangerouslyAuthenticate` stores a credential helper (readable by any process). https://docs.e2b.dev/sandbox/git-integration.md
  dkify v2 already uses `GIT_ASKPASS` + `DK_EXECUTION_GITHUB_TOKEN` (worker.py:70, :191) — equivalent exposure.
- GitHub App installation tokens: expire **1 h**; can be down-scoped by `repositories`/`repository_ids` and
  `permissions`. https://docs.github.com/en/rest/apps/apps#create-an-installation-access-token-for-an-app

### 1.5 Pricing (https://e2b.dev/pricing, https://docs.e2b.dev/billing.md)

Per second while running: **$0.000014/vCPU-s, $0.0000045/GiB-s**. 2 vCPU/4 GiB ≈ $0.17/h; 4 vCPU/8 GiB ≈ $0.33/h.
Hobby $0 + $100 one-time, 20 concurrent, 1 sandbox create/s; Pro $150/mo, 100 concurrent (to 1,100 w/ add-on),
5 creates/s. Paused-storage price not stated (**unverified**). LLM spend dominates sandbox spend by 1–2 orders.

### 1.6 SDK calls DK-OS uses

`Sandbox.create`, `sandbox.commands.run(cmd, {background, envs, onStdout, timeoutMs})`, `sandbox.files.write/read`,
`sandbox.getHost(port)`, `sandbox.pause()/Sandbox.connect(id)`, `sandbox.kill()`. SDK ≥2.49.1 auto-retries 429 with
`Retry-After`. E2B also ships ready templates `claude` / `codex` (Claude Code / Codex preinstalled).
https://docs.e2b.dev/agents/claude-code.md, https://docs.e2b.dev/agents/codex.md

---

## 2. OpenHands on E2B

- **No official E2B workspace in the V1 SDK.** `openhands-workspace` ships `docker`, `remote_api` (OpenHands Runtime
  API), `cloud`, `apptainer`, `agent_sandbox` (k8s) only (repo tree @ main). No E2B hits in software-agent-sdk code or
  issues. E2B was a **V0 runtime** (legacy doc https://docs.openhands.dev/openhands/usage/v0/runtimes/V0_e2b); third-party
  runtimes were moved out of the main repo in 2025 (https://github.com/OpenHands/OpenHands/issues/9212) and the V0
  E2B runtime had breakage (https://github.com/OpenHands/OpenHands/issues/9126).
- The generic `RemoteWorkspace(host, api_key, working_dir)` talks to any agent-server over HTTP/WS, but its client
  headers are only `X-Session-API-Key` (`sdk/workspace/remote/remote_workspace_mixin.py:75`) — reaching an E2B port with
  `allowPublicTraffic:false` needs the extra `e2b-traffic-access-token` header → subclass/override `client`
  (small, but an unsupported seam). A TypeScript client exists (`clients/typescript/src/workspace/remote-workspace.ts`).
- Agent-server facts relevant here (source `openhands-agent-server/.../config.py`, `docker/Dockerfile`, `sockets.py`):
  port 8000 (`ARG PORT`), user `openhands`, ENTRYPOINT `tini -- python -m openhands.agent_server`; auth
  `OH_SESSION_API_KEYS_0`; `OH_SECRET_KEY` encrypts persisted secrets (else redacted → no full restore);
  WS `/sockets/events/{conversation_id}`; REST under `/api`; `conversations_path`, `workspace_path`,
  `conversation_worktree_root`; `max_concurrent_runs` (10); **`webhooks: [{base_url, headers, event_buffer_size, flush_delay, num_retries, max_queue_*}]`
  → POSTs to `{base_url}/events` and `{base_url}/conversations`** (a built-in push channel); goals API
  `POST /api/conversations/{id}/goal|goal/stop|goal/resume` (https://docs.openhands.dev/sdk/guides/agent-server/conversation-goals.md);
  image bakes ACP providers (`/acp-node`: claude-agent-acp, codex-acp) and `/etc/claude-code/managed-settings.json`
  allowing Edit/Read/Bash; sets `OH_ACP_SKILL_SOURCING=openhands_managed`.
- `StartConversationRequest` accepts `workspace, worktree, secrets (Static|LookupSecret{url,headers}), hook_config,
  plugins: [PluginSource{source: 'github:o/r'|git url|local path, ref, repo_path}], agent_definitions, max_iterations,
  confirmation_policy, security_analyzer, initial_message, tags` (`sdk/conversation/request.py`).

### Option A — agent-server in the sandbox, DK-OS drives it remotely
Template `fromImage(agent-server)`; after create DK-OS runs `commands.run('openhands-agent-server', {background, envs:{OH_SESSION_API_KEYS_0, OH_SECRET_KEY}})`,
polls `/ready` via `getHost(8000)` + traffic token, then `POST /api/conversations` per phase/task and subscribes to WS
(or configures `webhooks` to DK-OS).
+ ready REST/WS, persistence, worktree-per-conversation, goals API, live "attach" (VSCode/UI) for humans.
− The orchestrator (phase order, waves, gates, judge, merge, PR) lives in **NestJS** → re-implements dkify's pipeline in TS,
  holds long WS sessions for hours across DK-OS deploys; two auth layers; server start per run (~2–10 s; cold
  import ~10 s unless bytecode precompiled); public ingress surface; RemoteWorkspace header gap.

### Option B — in-sandbox driver using the SDK directly (LocalWorkspace)  ← recommended
Template contains the SDK + dkify; DK-OS does exactly what it does today: `commands.run('python -m dkify.hosted run --request /run/req.json --root /home/user/repo', {background})`.
The driver runs `Conversation(agent, workspace=<worktree>, persistence_dir=…, callbacks=[emit])` in-process and
posts events/results outbound to `DK_EVENTS_URL`/`DK_RESULT_URL` (existing `poster.py`).
+ Same dispatch shape as v2 (lowest DK-OS change); no inbound port; orchestration in Python next to dkify's own
  parsers (tasks, graph waves, gates, tag check, stage status); one process to reason about for security.
− No live attach UI (add later by also starting agent-server on localhost only, or exposing it behind the traffic token);
  driver must implement resume itself (persistence_dir + checkpoints — see §3).

Hybrid for later: the driver can talk to a **localhost** agent-server via `RemoteWorkspace('http://127.0.0.1:8000')`
(no header problem, no public exposure) if agent-server-only features (goals API, webhooks, attach) become needed.

---

## 3. Pipeline "brief/plan → spec → plan → tasks → implement → PR" on OpenHands

**Shape**: the driver is a deterministic state machine; the LLM does one bounded phase at a time; dkify core
verifies every phase boundary. Phases: `specify → clarify(auto) → plan → tasks → graph → analyze → [stage] →
implement(waves) → verify → deliver`. `from`/`to` in the request select a sub-range (e.g. existing plan → PR).

- **Skills (same SKILL.md bodies)**: ship dkify's command surface as an OpenHands/Claude-Code-format **plugin** at
  `/opt/dkify/plugin` (`.plugin/plugin.json` or `.claude-plugin/`, `skills/<name>/SKILL.md`, `hooks/hooks.json`,
  `agents/*.md`) and pass `plugins=[PluginSource(source='/opt/dkify/plugin')]` — or write them to `.agents/skills/`
  in the checkout (OH `load_project_skills` reads `.agents/skills`, `.openhands/skills`, AGENTS.md/CLAUDE.md; it does
  **not** read `.claude/skills` — `openhands.md` §1). Each phase = a fresh `Conversation` whose first message invokes
  the skill (`invoke_skill('dk-specify')` / "Run dk-specify on this brief: …"), with `AgentContext(system_message_suffix=…)`
  carrying the headless contract (no questions; decide and log to `## Clarifications`, as dk-auto does).
  https://docs.openhands.dev/sdk/guides/skill.md, https://docs.openhands.dev/sdk/guides/plugins.md
- **Phase acceptance (deterministic, outside the LLM)**: after each conversation the driver runs the stdlib core:
  spec exists + `## Clarifications`; `dkify tasks --json` parses; `dkify graph waves --json` acyclic; analyze
  findings under threshold; `dkify tag check --severity error`. Fail → one repair turn in the same conversation, then
  lane escalation, then `outcome=blocked`.
- **Gates**: (1) in-loop `Stop` **command hook** (Claude-Code-compatible JSON; exit 2 blocks finishing) running
  `dkify gate run --task <id>`; (2) **authoritative re-run by the driver** via `workspace.execute_command` after the
  conversation ends — never trust the agent's claim. Gates are loaded from `.dk/gates.yaml` **at `sourceRevision`**
  (`git show <base>:.dk/gates.yaml`), not the working tree, so the agent cannot weaken them. Red → rollback worktree
  (dkify semantics), escalate lane once, else `gate_failed`. https://docs.openhands.dev/sdk/guides/hooks.md
- **Per-task conversations in worktrees**: driver `git worktree add` per task in a wave (graph-proven disjoint),
  one `Conversation(workspace=wt)` each, run concurrently (`arun` + `asyncio.gather`, cap `maxParallel`), merge back
  in task order, re-run gates on the merged tree. OH sub-agents share one dir, so do not use TaskToolSet for this.
  https://docs.openhands.dev/sdk/guides/convo-async.md
- **Lanes**: `.dk/models.yaml` lanes (fast/docs/mid/premium/judge) → `LLMProfileStore` profiles whose `base_url` is
  the DK-OS LiteLLM proxy and `model` a proxy alias; `[model:<lane>]` markers pick the profile; escalation =
  `conversation.switch_profile(next)` + failure report. `FallbackStrategy` only for transient errors.
- **Judge**: per task `run_goal(conversation, objective=<task acceptance>, judge_llm=<judge lane>, max_iterations=N)`
  → `GoalOutcome{complete|capped, verdict{score, missing}}`; plus a final whole-diff review conversation on the judge
  lane before delivery. Critic `APIBasedCritic` needs the OpenHands proxy — skip. https://docs.openhands.dev/sdk/guides/convo-goal.md
- **PR**: driver commits with `Dkify by Data Kinetic` author + trailer (`.dk/memory/attribution.md`), pushes
  `dk/<feature>/<runId>` using a GitHub App installation token scoped to **one repo, `contents:write` only (no
  `workflows`, no `pull_requests`)**. Recommended: **DK-OS opens the PR** from the result (`headBranch`, title, body
  rendered by the driver) with its own App credentials, so the sandbox never holds PR/admin scope. Alternative
  (owner's literal reading): driver runs `gh pr create --draft` with a token that adds `pull_requests:write`.
  Token lifetime 1 h → long runs refresh via a `LookupSecret(url=DK-OS /v1/runs/{id}/git-token, headers=run token)`
  or, when E2B Secrets GA, egress-injected `Authorization` for `github.com` (**unverified** that git's HTTPS traffic
  passes through the transform proxy the same way).
- **Streaming**: OH event callbacks (`visualizer=None`) → projected to `dk.execution.event.v3` rows (phase/task/gate/
  judge/usage/checkpoint; **no prompts, tool args or file contents**, [NOLOG]) → poster batches 1–100 to
  `DK_EVENTS_URL`. Also append dk.run.v2 records to `.dk/runs/events.jsonl` (the core↔ops seam from `dkos.md` §2) and
  return them in the result so DK-OS's run/Feature upsert consumes the same `dk.run.v2` + `dk.graph.v1` +
  `dk.stage-status.v1` shapes it already ingests via run-sync.
- **Resumability**: two layers. (a) Durable: push a checkpoint commit on the run branch at every phase/wave boundary
  and record `checkpoint{phase, wave, sha}` in events; a new sandbox can resume from git alone. (b) Fast: E2B
  `lifecycle.onTimeout='pause'` + OH `persistence_dir=/home/user/.dkos/conv/<id>` (+ `OH_SECRET_KEY`-equivalent so
  secrets aren't redacted on restore); DK-OS `Sandbox.connect(id)` then `dkify.hosted resume`. Pause also resets the
  24 h Pro window.
- **Cost**: `conversation.conversation_stats.get_combined_metrics()` per conversation, summed per lane → `costCents`,
  `tokensIn/Out`; `max_budget_per_run` from `limits.budgetCents` as soft stop; **hard stop = per-run LiteLLM virtual
  key budget** (already how DK-OS scopes the sandbox LLM key). https://docs.openhands.dev/sdk/guides/metrics.md
- **Secrets**: never in prompts; OH `SecretRegistry` (`update_secrets`) injects on reference and masks in outputs
  (https://docs.openhands.dev/sdk/guides/secrets.md); prefer E2B egress injection for the LiteLLM key when available,
  so no in-VM process can read it.

### ACPAgent (Claude Code / Codex in the sandbox) vs native Agent

| | native `Agent` (LiteLLM) | `ACPAgent` claude-code / codex |
|---|---|---|
| Parity with local dkify users | different loop, same skills | **same agent + native skills/hooks** |
| Tools/critic/condenser/SDK hooks | all | none; SDK hooks around ACP tool calls **unverified**; rely on CC/Codex hooks |
| Permissions | policy configurable | **auto-approved** |
| Lanes / routing via LiteLLM proxy | native | via `ANTHROPIC_BASE_URL` / codex provider base_url (**unverified** end-to-end with proxy aliases) |
| Event granularity & cost | full events, per-LLM metrics | coarser (ACP usage captured into `LLM.metrics`) |
| Billing | API/proxy keys | API key; subscription OAuth in multi-tenant hosting is policy-risky (see `openhands.md` §5) |
| Image | SDK only | + node + ACP adapters (already baked in agent-server image) |

Recommendation: **native Agent by default** (control, routing, events, gates); `agentBackend: "acp:claude-code"|"acp:codex"`
as an opt-in per request for parity/eval runs. Keep gates and judging in the driver either way.

---

## 4. Security

- **Auto-approve is inherent** (headless `NeverConfirm`); the E2B microVM is the boundary. `LLMSecurityAnalyzer`/
  `ConfirmRisky` are tripwires only (log `sandbox_violation`), not controls.
- **Egress**: `denyOut: allTraffic` + `allowOut`: `github.com, api.github.com, codeload.github.com,
  objects.githubusercontent.com, pypi.org, files.pythonhosted.org, registry.npmjs.org, <litellm-proxy>, <dkos-ingest>`
  plus per-project additions from central config. Domain rules are 80/443 only. Disable OH telemetry/Laminar
  (`lmnr`), `OPENHANDS_SUPPRESS_BANNER=1`, telemetry exporter `none`.
- **Token scoping**: LiteLLM virtual key per run with budget + model allowlist + short TTL; `DK_EVENTS_TOKEN` bound
  to `runId`, write-only to events/result (or workload-identity JWT when GA); GitHub token one repo, `contents:write`,
  no `workflows` (agent cannot alter CI to exfiltrate secrets), 1 h; protect default branch with rulesets so a
  contents token can't push to it. Anything in `envs` is readable by the agent — assume it leaks into the transcript.
- **Prompt injection from repo content**: OH auto-loads `AGENTS.md`, `CLAUDE.md`, `.agents/skills`, `.openhands/*`,
  path rules and repo hooks; issue/brief text is also untrusted. Mitigations: load dkify skills from the image, not the
  repo (`load_project_skills` only for AGENTS.md context, or disable repo hooks/plugins); gates/tags/models from the
  base revision; driver-side re-verification; diff-size and path-scope checks before push (deny changes to
  `.github/`, `.dk/gates.yaml`, `.dk/tags.yaml` unless the task declares them); redaction server-side (DK-OS
  `redact.ts`) and emit-side whitelist; PR opened as **draft** and never auto-merged.
- Supply chain: pin OpenHands packages exactly (near-daily releases, deprecations inside minors), pin base images by
  digest, Trivy scan as dkify does today.

---

## 5. Recommended architecture and contract

```
DK-OS (NestJS)                                   E2B sandbox  (template dkos-runtime:<sha>)
 dispatch ─ e2b-provider.ts ─ Sandbox.create ──▶ /opt/dkify/bin/dk-hosted run --request /run/req.json
   │  envs: DK_EVENTS_URL/RESULT_URL/TOKEN,         ├─ dkify core (stdlib CLI): tasks, graph, gates, tag, stage
   │        per-run LiteLLM key, GH token           ├─ dkify.hosted driver (py3.12, openhands-sdk/tools pinned)
   │  network: allowlist; lifecycle: pause          │    Conversation per phase / per task (worktree)
   │                                                ├─ git, gh, uv, node, (ACP adapters optional)
   ◀── POST events (1-100) ──────────────────────── ├─ poster.py  (reused)
   ◀── POST result v3 ───────────────────────────── └─ git push dk/<feature>/<runId>
 opens draft PR (GitHub App) · upserts Feature/Run from result.runs[] + feature{graph,stage}
```

**Image** `ghcr.io/data-kinetic/dkos-runtime:<sha>` (own Dockerfile, not `FROM agent-server:latest`):
`python:3.12-slim-bookworm` (Debian: E2B-supported, glibc for litellm/tree-sitter wheels) + `git gh make bash curl
tini` + `uv` + Node LTS (only if ACP backends enabled) + venv `/opt/dkify/venv` with pinned
`openhands-sdk==X openhands-tools==X` (+ `openhands-agent-server==X` optional for attach; ~300–520 MB) + dkify core
wheel + `dkify-hosted` wheel + `/opt/dkify/plugin` (rendered skills/hooks/agents) + seals `/opt/dkify/runner-pin`,
`/opt/dkify/commands-digest.txt`, `/opt/dkify/openhands-pin`. Keep `/dkify/dist/*.whl` and `python -m dkify.execution`
(v2) inside the same image for the dual-run period. Build step `python -m compileall` the venv (cold import 10 s →
~2 s). E2B: `Template().fromImage('ghcr.io/data-kinetic/dkos-runtime@sha256:…', creds).setUser('user').setReadyCmd('dkify --version')`,
`Template.build(t, 'dkos-runtime', {cpuCount: 4, memoryMB: 8192})` tagged `<sha>` from DK-OS CI on each pin bump.
No start command (per-run secrets).

**Entrypoint**: `dk-hosted run|resume|prepare --request <file|-> --root <dir>`; `prepare` = v2 semantics (clone at
`sourceRevision` via askpass, verify pins/digest, clean tree); exit codes as v2.

**`dk.execution.v3` request** (new file; v2 stays frozen [FROZN]):
```
schema:"dk.execution.v3"; identity: internalRunId, runId, orgId, attempt, projectId, repositoryId,
repositoryUrl, sourceRevision, workspaceId?, agentSessionId?, parentRunId?
pipeline: { from: "brief"|"spec"|"plan"|"tasks"|"implement", to: "spec"|"plan"|"tasks"|"implement"|"deliver" }
input:    { brief?: string(≤64KiB), featureId?: string, taskIds?: string[] }
agent:    { backend: "openhands"|"acp:claude-code"|"acp:codex", lanes: {<lane>: <proxy model alias>},
            routing?: dk.routing.v1 ref, judge: {lane, maxRounds, minScore} }
limits:   { budgetCents, maxWallSeconds, maxParallel, maxIterationsPerConversation, maxDiffLines? }
gates:    { selection: [...], source: "base" }
delivery: { mode: "none"|"branch"|"pr", headBranch, baseBranch, draft: true, openedBy: "dkos"|"sandbox" }
resume:   { checkpointSha?, sandboxId?, phase?, wave? }
runner:   { version, pin, runtime: {openhands: "1.49.6", image: "sha256:…"} }
```
**`dk.execution.event.v3`**: v2 envelope (`eventId, seq, eventType, timestamp, payload`) with eventType ∈
`run.started, phase.started, phase.finished, artifact.written{path,sha256}, task.started, task.finished,
gate.result{name,status,durationMs}, judge.verdict{score,complete}, llm.usage{lane,costCents,tokensIn,tokensOut},
checkpoint{phase,wave,sha}, delivery.pushed{branch,sha}, pr.opened{number,url}, run.paused, heartbeat, error{code}`.
**`dk.execution.result.v3`**: v2 fields (`status, outcome, commitSha, artifacts, gates, tokensIn/Out, costCents,
errorMessage, deliveryError`) + `phases[]{name,outcome,costCents}`, `tasks[]{id,outcome,lane,escalated}`,
`delivery{branch,headSha,prTitle,prBody,pr?{number,url}}`, `runs[]` (dk.run.v2 records), `feature{graph: dk.graph.v1,
stageStatus: dk.stage-status.v1}`, `checkpoint`. Outcomes reuse the existing enum.

**Migration (dual-run)**
1. Build `dkos-runtime` image containing both runners; DK-OS keeps sending v2 → `python -m dkify.execution` (no
   behaviour change); `GET /v1/capabilities` adds `dk.execution.v3`. Cut `release/3.0` LTS for v2 fixes (`dkos.md` §4A).
2. Shadow: DK-OS sends v3 `pipeline{from:"brief", to:"tasks"}`, `delivery.mode:"none"` alongside v2 refinement runs on
   the same `sourceRevision`; compare artifacts, gates, cost. Per-org flag.
3. v3 `to:"implement"` with `delivery:"branch"`; DK-OS opens draft PRs. v2 still default.
4. v3 default `to:"deliver"`; v2 accepted for one major, then removed from the image (not from the LTS line).
   Freeze v3 schemas by sha256 once step 3 ships; fixture `fixtures/contracts/dkos-execution/v3.json`.
Code placement: driver lives in `dkify-ops` (`dkify.hosted`, py≥3.12, OpenHands deps) — core never imports OpenHands.

## Open questions / unverified
- Published agent-server minimal tags and semver tags (only `latest-*` + sha tags observed).
- E2B Secrets / workload identity GA dates (private beta today); whether transforms apply to git smart-HTTP.
- ACP backends through the DK-OS LiteLLM proxy aliases; SDK hook firing around ACP tool calls.
- E2B paused-sandbox storage pricing.
