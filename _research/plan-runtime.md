# Plan — DK-OS hosted runtime (`dkos-runtime`)

*2026-09-28 · status: **PROPOSAL — for owner review** · stages R0–R6 of [plan-lazarus.md](plan-lazarus.md) §6 · research: `native/{dkos-runtime,openhands,dkos}.md`*

> DK-OS dispatches a brief, spec or feature to an **E2B sandbox**. An **OpenHands SDK driver** inside it runs the same pipeline a developer runs locally with dkify: spec → plan → tasks → analyze → implement (waves, gates, judge) → **branch**. DK-OS then opens the draft PR. Every step streams events back, and a dead sandbox resumes from its last checkpoint.

---

## 1. Shape

```
DK-OS (NestJS)                                      E2B sandbox · template dkos-runtime:<sha>
 POST /runs/dispatch                                 /opt/dk/bin/dk-hosted run --request /run/req.json
  ├─ issues a per-run LiteLLM key (budget, models)    ├─ dk-hosted driver     (dkos-runtime; OpenHands SDK, pinned)
  ├─ mints a repo-scoped GitHub token (1 h)           ├─ dkify CLI            (tasks, graph, task verify, swarm, tag, stage, jev)
  ├─ e2b-provider.ts: Sandbox.create + commands.run   ├─ dk-core agentkit    (judge, nudge, tiers, redaction; pinned tag)
  │   (secrets injected at run, never baked)          ├─ dkify skills plugin (the same SKILL.md bodies, from the image)
  ◀── POST events  dk.execution.event.v3 ───────────── ├─ git, gh, uv, node (ACP backends only)
  ◀── POST result  dk.execution.result.v3 ──────────── └─ git push dk/<feature>/<runId>
  opens the draft PR (GitHub App) · ingests runs[] as dk.run.sync.v2
```

**Who owns what:**

| Piece | Repo | Why there |
|---|---|---|
| Deterministic pipeline tools: task state, waves, gates, commit or rollback, merge, tags, stage, Jev | **dkify** | The same code as the local developer loop; the driver calls the CLI and never re-implements it |
| Model gateway for single structured calls: judge verdicts, nudges, classifiers; tiers; classification routing; redaction; logs | **dk-core** (dk-harnesses), consumed at a pinned tag | Already built, 99% covered. Needs one change: no Postgres (R0) |
| Agent loop: conversations, tools, worktree workspace, persistence, cost metrics | **OpenHands SDK** (pinned) | Not ours to build |
| Driver, `dk.execution.v3`, events and result, checkpoints, image, E2B template | **dk-os** (`infra/e2b/runner`, `infra/e2b/dkos-runtime`, `packages/contracts/dkify`) | Beside the E2B templates, the sandbox provider and the vendored contracts it already has; one PR changes both sides of v3. Python 3.12 and ~500 MB of dependencies stay out of the dkify core |
| Dispatch, per-run keys, egress policy, PR opening, event and result ingest | **DK-OS** | The control plane |

## 2. Principles

1. **One pipeline, two hosts.**
   - The sandbox runs the same skills, the same `tasks.md` grammar and the same `dkify task verify` as a laptop.
   - The driver adds orchestration only: no second gate runner, parser or merge.
2. **The sandbox holds no secret it does not need, and nothing long-lived.**
   - A per-run LiteLLM key, with a budget and a model allowlist.
   - A repo-scoped GitHub token with `contents:write` only, no `workflows`, lasting 1 hour.
   - A run-bound events token.
   - Egress is limited to an allowlist: GitHub, PyPI/npm, the LiteLLM proxy and DK-OS.
3. **Gates come from the base revision.** The agent cannot weaken what judges it. Edits to `.github/`, gate config or tag config are refused before the push.
4. **Emit everything, leak nothing.**
   - Events carry state and numbers, never prompts, tool arguments or file contents.
   - Redaction runs through dk-core `telemetry.redact` before anything leaves.
5. **Resumable by construction.** A checkpoint commit at every phase and wave boundary. `resume` continues from a checkpoint in a fresh sandbox.
6. **Pinned, never latest.** Pin the image digest, the OpenHands version, dk-core and dkify. A weekly bump job is the only way versions move.

## 3. R0 — dk-core agentkit without Postgres (in dk-harnesses)

**Why.** `dk_core.agents.run()` holds a Postgres connection throughout. It uses it for:

- the idempotency lookup (`_stored`);
- the run and model-call records (`_Recorder`);
- the evidence archive and quote verification;
- quarantine;
- the budget ledger (`runs.budget`).

A sandbox has no database.

**Change.** Introduce an `AgentStore` protocol in `dk_core.agents` with five operations:

- `lookup(call) -> AgentResult | None`
- `record_start/record_end`
- `archive(blob)` / `fetch(sha)` / `verify(citation)`
- `quarantine(...)`
- `reserve(scopes, amount) -> Reservation`, `settle`, `release`

Two implementations:

- **`PgStore`:** today's behaviour, moved behind the protocol, with no change to rows or SQL. Fold in review item 8 here: an advisory lock on `(harness, operation key)` around lookup and reserve, plus a sweeper that releases reservations older than the call timeout.
- **`LocalStore`:** stdlib `sqlite3` in `/run/dk/agents.sqlite`, with the evidence archive as files under `/run/dk/evidence/<sha256>`.
  - The budget is reserved locally against the request's `limits.budgetCents`.
  - The per-run LiteLLM key's budget is the hard cap. The local ledger exists to stop early and to report, not as the authority.

**Rest of R0:**

- **Signature.** `agents.run(store, call, …)`. `agents.run_pg(conn, …)` stays as a one-line wrapper, so harness callers don't change.
- **Packaging.** `psycopg` moves to an extra, `dk-core[pg]`, so the runtime installs without libpq. Postgres modules import it lazily.
- **Tests.** The existing `agents` tests are parametrised over both stores. `LocalStore` gets its own crash-between-reserve-and-settle test.
- **Also fixed in R0** (review items 6–7, which the runtime would inherit): `ClaudeCliRunner` must not retry a timeout 3 times while recording zero spend, and must run isolated (`--strict-mcp-config`, empty setting sources, a temporary working directory).
- **Tier vocabulary.** dk-core tiers are `none, fast, mid, premium, judge, private`, and dkify lanes are `fast, docs, mid, premium, judge`. Add `docs` to dk-core, pointing at the same model as `fast` by default, so one word means one thing on both sides.
- **Release.** Tag `dk-core--v0.2.0` (per-package tags, D001).

**Exit gate:**

- the full dk-harnesses suite passes on both stores;
- `mypy --strict` is clean per package;
- a harness CLI's behaviour is byte-identical (the `dk.cli-result.v1` fixtures);
- `pip install dk-core==0.2.0` without `[pg]` imports `dk_core.agents` in under 1 s.

**Size: M.**

## 4. The contract: `dk.execution.v3` (additive; v2 stays frozen)

**Request:**

```
schema: dk.execution.v3
identity:  internalRunId, runId, orgId, attempt, projectId, repositoryId, repositoryUrl,
           sourceRevision, workspaceId?, agentSessionId?, parentRunId?
pipeline:  { from: brief|spec|plan|tasks|implement,  to: spec|plan|tasks|implement|deliver }
input:     { brief?: ≤64 KiB, featureId?, taskIds?[] }
agent:     { backend: openhands|acp:claude-code|acp:codex,
             lanes: { fast|docs|mid|premium|judge: <proxy model alias> },
             judge: { lane, maxRounds, minScore }, classificationCeiling: public|internal|confidential|restricted }
limits:    { budgetCents, maxWallSeconds, maxParallel, maxIterationsPerConversation, maxDiffLines? }
gates:     { source: base }                         # never the agent's working tree
delivery:  { mode: none|branch|pr, headBranch, baseBranch, draft: true, openedBy: dkos }
resume:    { checkpointSha?, phase?, wave? }
runner:    { version, pin, runtime: { openhands, dkCore, dkify, image: sha256:… } }
```

**Events** (`dk.execution.event.v3`): the v2 envelope (`eventId`, `seq`, `eventType`, `timestamp`, `payload`), with these event types:

| Kind | Event types |
|---|---|
| Run | `run.started`, `run.paused`, `heartbeat` |
| Phase and task | `phase.started`, `phase.finished`, `task.started`, `task.finished` |
| Outputs | `artifact.written {path, sha256}`, `checkpoint {phase, wave, sha}`, `delivery.pushed {branch, sha}` |
| Verdicts | `gate.result {name, status, ms}`, `judge.verdict {task, verdict, score}` |
| Cost and escalation | `llm.usage {lane, costCents, tokensIn, tokensOut}`, `nudge {task}`, `escalation {task, from, to}` |
| Failure | `error {code}` |

**Result** (`dk.execution.result.v3`): the v2 fields, plus:

- `phases[]`;
- `tasks[]`, as `dk.task-attempt.v1` lines, which are what `dkify report review` already reads;
- `delivery {branch, headSha, prTitle, prBody}`;
- `runs[]`, as `dk.run.v2`, for DK-OS run sync;
- `feature {graph, stageStatus}`;
- `checkpoint`.

**Fixtures and freeze:**

- `fixtures/contracts/dkos-execution/v3.json`, with request, events and result recorded per scenario.
- The schemas are frozen by sha256 (`[FROZN]`) once R5 ships. Until then they may change, and every change is noted in the fixture changelog.

## 5. The driver (`dk-hosted`)

```
prepare   clone repositoryUrl@sourceRevision (askpass → GitHub token), verify pins/digests, clean tree,
          dkify sync (skills from /opt/dk/share, never from the repo), load gates+tags from the base commit
run       for phase in pipeline[from..to]:
            brief→spec→clarify(auto, recorded)→plan→tasks : one fresh Conversation per phase, the phase's
                SKILL.md as the task, dkify verifies the output (tasks parse, graph check, tag check)
            analyze                                        : /dk-analyze --for-build (Jev coverage) → build-plan.md
            implement: per stage, per wave (dkify graph waves / swarm prepare):
                per task: worktree + Conversation(lane profile) → dkify task verify (gates from base)
                red → fix ≤2 → escalate one lane (switch_profile) → env failure = blocker, move on
                wave end → dkify swarm merge (serial, conflicts abort the lane)
                stage end → judge (dk-core agents.run on the judge lane, per build-plan review list)
                          → changes_required = new task row; dkify check
            checkpoint commit + event at every phase/wave boundary
deliver   final judge over the full diff → push dk/<feature>/<runId> → result v3 (DK-OS opens the PR)
resume    fresh sandbox: prepare at checkpointSha, continue from phase/wave
```

**Design points:**

- **Agent loop.** An OpenHands `Conversation` runs in a `LocalWorkspace` rooted at the task's worktree, with `persistence_dir` set to `/run/dk/conv/<task>`.
  - Lanes are `LLMProfileStore` profiles pointing at the proxy aliases from `agent.lanes`.
  - Escalation is `switch_profile`, followed by a message giving the gate output.
- **Gates inside the loop.** An OpenHands Stop hook runs `dkify task verify --dry-run`, a new flag that runs the gates without committing, and exits 2 while red, so the agent cannot finish early. The driver then runs the real `dkify task verify`.
- **Judge and nudge** go through `dk_core.agents.run(LocalStore, …)`. That gives structured output (the `dk-judge` JSON), classification routing, budget accounting and quarantine of ungrounded claims for free. OpenHands' `run_goal` isn't used; one gateway is simpler.
- **Stalls.** When a task makes no progress for N minutes, the dkify nudge generator writes the instruction and `conversation.send_message` delivers it. The same safety rails apply as locally.
- **Backend.** The native OpenHands agent is the default. `acp:claude-code` and `acp:codex` are per-request options that bill to the same proxy key. ACP auto-approves tool calls, so it runs with a stricter egress list and no `gh` token until delivery.
- **Prompt injection.**
  - Skills come from the image.
  - Repo `AGENTS.md` and `CLAUDE.md` are read as context, not instructions: the dk-core untrusted-data preamble is prepended to phase prompts.
  - Gates and tags come from the base commit.
  - `.github/` changes are refused.

## 6. Stages

| Stage | Delivers | Exit gate | Size |
|---|---|---|---|
| **R0** | dk-core agentkit without Postgres (§3), in dk-harnesses | both stores pass the suite; `dk-core--v0.2.0` tagged | M |
| **R1** | dk-os spec + `infra/e2b/runner` skeleton; the `dk.execution.v3` schemas and fixtures; an acceptance harness with fake OpenHands (scripted conversations), fake DK-OS endpoints and fake LiteLLM; dkify `task verify --dry-run` | fixture round-trip; the harness drives a scripted brief → tasks run with zero network | S–M |
| **R2** | Image and template `infra/e2b/dkos-runtime` (python:3.12-slim, pinned OpenHands, `compileall`), built by the existing `e2b-templates.yaml`, which stages the dkify wheel (as today) and the dk-core wheel (`dk-core--v0.2.0`, same pattern) (4 vCPU / 8 GiB, no start command); `dk-hosted prepare`; a weekly pin-bump job | the E2B sandbox cold-starts in under 10 s to `dk-hosted --version`; `prepare` on a fixture repo verifies pins and a clean tree | M |
| **R3** | The planning phases (brief → spec → clarify → plan → tasks → analyze) with checkpoints and events | on staging, the fixture brief reaches `tasks.md` and `build-plan.md` with `graph check` clean; resume after a killed sandbox continues from the checkpoint | M |
| **R4** | Implement: worktrees, the Stop-hook gate, escalation, env blockers, `swarm merge`, judge and nudge via dk-core, stage close with `autoclose = local` | on the fixture feature, 2 waves × 3 tasks go green; an injected red task escalates once; an injected conflict aborts only its lane; `report review` reads the result's `tasks[]` | L |
| **R5** | Delivery (push branch, final judge), `dk.execution.result.v3`, event poster (ported from 3.x `dkify.execution`), plus the DK-OS side (§7) | on staging, a brief becomes a draft PR opened by DK-OS; events and cost show in DK-OS; no secret in any event (scanned) | M |
| **R6** | Dual run, then v3 as default: shadow (v3 brief → tasks, no delivery) next to v2; then implement with branch delivery; then default; retire v2 from the image; freeze the v3 schemas | two weeks of shadow parity (artifacts, gates, cost within 20%) on an opt-in org; then the default switch | M |

**Effort:** about 4–5 weeks. R0 can start now in parallel with anything else. R1–R2 overlap, R3–R4 are the core, and R5–R6 involve DK-OS.

## 7. DK-OS side (in the DK-OS repo)

1. **Dispatch.** `e2b-provider.ts` gains a v3 path: `Sandbox.create` from the pinned template, `commands.run` with per-run envs, background; `lifecycle: {onTimeout: pause}`; egress `allowOut`.
2. **Per-run LiteLLM key.** Budget = `limits.budgetCents`, model allowlist = the lane aliases, TTL = `maxWallSeconds` plus a margin. It is revoked on the result.
3. **GitHub App.** A repo-scoped installation token for the push, and the App opens the draft PR from `result.delivery`.
4. **Ingest.** Events v3 (idempotent on `eventId`/`seq`), result v3, and `runs[]` upserted through the existing `dk.run.sync.v2` path.
5. **Capabilities.** `GET /v1/capabilities` advertises `dk.execution.v3`; the per-org flag gates shadow mode and the default.
6. **The LTS line.** `release/3.0` keeps building the v2 image until R6 removes v2 from the default path.

## 8. Risks

| Risk | Mitigation |
|---|---|
| OpenHands churns (near-daily releases, deprecations) | Pin exactly; a weekly bump job runs the R1 acceptance harness and the R3/R4 staging scenarios before moving the pin |
| ACP backends bypass OpenHands hooks | They are not the default; the gate is re-run by the driver regardless; stricter egress |
| Claude subscription billing via ACP is unclear | Everything bills through the DK-OS LiteLLM proxy key; no subscription tokens in sandboxes |
| Long runs outlive the 1 h GitHub token | The token is needed only at `prepare` (clone) and `deliver` (push); a DK-OS `LookupSecret` endpoint re-mints it on demand |
| E2B paused-sandbox storage cost is unknown | Resume uses the checkpoint commit in a fresh sandbox by default; pause/resume is an optimisation behind a flag |
| The driver quietly re-implements dkify | A review rule: any tasks, graph, gate or merge logic in `dkos-runtime` is a bug. Call the CLI with `--json` |

## 9. Decisions for the owner

| # | Decision | Recommendation |
|---|---|---|
| RD1 | Repo | **dk-os** (decided 2026-09-28, replacing a separate `dkos-runtime` repo): `infra/e2b/dkos-runtime/` (template), `infra/e2b/runner/` (driver, its own uv project), `packages/contracts/dkify/schemas/*.v3.json`. It reuses `e2b-templates.yaml` (pinned private-wheel staging, immutable `main-<sha>` builds), `packages/sandbox` (`e2b-provider.ts`, `litellm-key.ts`, `github-grant.ts`) and the contracts drift tests. It lands as its own dk-os spec, coordinated with `002-dkos-v3-platform` |
| RD2 | dk-core consumption | **A pinned per-package tag** (`dk-core--v0.2.0`) plus the R0 store protocol; no `dk-agentkit` split until a third consumer exists |
| RD3 | Default backend | **The native OpenHands agent through the DK-OS LiteLLM proxy**; ACP Claude Code / Codex per request |
| RD4 | Judge and nudge | **dk-core `agents.run`** (structured, routed, budgeted), not OpenHands `run_goal` |
| RD5 | Who opens the PR | **DK-OS via its GitHub App**; the sandbox only pushes a branch |
| RD6 | Budget authority | **The per-run LiteLLM key** is the hard cap; the local ledger only stops early and reports |
| RD7 | Resume | **A checkpoint commit in a fresh sandbox** by default; E2B pause as an optimisation |
