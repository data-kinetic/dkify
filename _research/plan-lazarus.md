# Plan Lazarus — rebuild dkify as the lightweight harness it promised to be

*2026-09-28 · rev 2 · status: **APPROVED 2026-09-28**: ship as **3.5.0**, keep the harness/plugin/marketplace YAML formats, build in `~/Code/dkify-v3`. The other decisions in §11 take their recommended option until the owner changes one.*

> **dkify** gives any repo a spec-driven workflow that Claude Code, Codex and OMP run *natively and fast*. The CLI **reports and verifies**; the agent does the work. It builds and installs **plugins and app harnesses**, logs every task, shows progress on a dashboard, and a watcher **nudges** stalled work along.
>
> **DK-OS** gets a full hosted runtime: an **OpenHands SDK driver in an E2B image** that takes a brief through spec, plan, tasks, implement and **PR**, using the same skills and reporting functions.

**Revision 2 changes the split in five ways:**

- Core keeps only the reporting and verifying functions.
- Plugins and harness building are **in** core, as the field guide and the plugins proposal describe.
- A per-task success log drives a review report and a standard HTML dashboard.
- There is a watcher that writes nudges with an LLM, per the dev-watcher brief.
- DK-OS gets a runtime on OpenHands and E2B.

**Evidence:**

| What | Where |
|---|---|
| Audit of 3.0.0rc4 | `_research/audit-3.0.0rc4/` |
| Native surfaces | `_research/native/` (codex, omp, openhands, dkos, dkos-runtime, features, plugins-harness) |
| Briefs | `_research/briefs/` (dev-watcher, v3-optimization) |
| Targets | `~/Code/dkify/_research/unify/` (field guide, `dkify.md`/`.json`, `DK-OS-v3.md`, plugins proposal) |

---

## 1. Why a rebuild

| | v1.0 (Aug 29) | 3.0.0rc4 (Sep 28) |
|---|---|---|
| src Python | 9.8k lines | **69.5k**, plus ~55k shipped inside templates/ |
| tests | 37 files | 303 files, **87k lines** |
| CLI | a handful of commands | **42 groups, 178 commands**; ~20 groups never used by any skill or hook |
| `/dk-implement` | agent works in context | agent runs a 2,046-line Python loop that spawns a **nested headless agent per task** |
| init | small | 97–147 files, a 105 MB `.dk/.venv`, 7–9 s |
| guardrails | — | hooks **exit 1 = never block**; CI passes when dkify is missing or zero checks ran |
| coupling | — | init/upgrade/check import 77% of the code; dkify ↔ dkd import each other |

The ideas worth keeping add up to about 5–8k lines, buried in 69k lines of machinery. **Port the ideas, not the code.**

## 2. Principles (each one is tested)

1. **Agent-native.** The agent works in its own session with its own subagents, worktrees, hooks and skills. Core never runs an agent loop.
2. **The CLI reports and verifies; it never hides work.**
   - Every command streams human lines, or NDJSON with `--json`.
   - Every state change appends to `.dk/runs/events.jsonl`.
   - Every task attempt appends to `.dk/runs/tasks.jsonl`.
   - A failure writes its full logs and prints where they are.
3. **Mutations are few, and named.** The CLI changes the repo in only these ways:
   - `init` and `sync` (rendered files)
   - `feature new`
   - `task verify`: commit on green, scoped rollback on red
   - `swarm prepare`, `merge` and `abort`
   - `plugin` and `harness` install and remove, `harness new`
   - `marketplace build` and `publish`
4. **Central once, override locally.** `.dk/overrides/<rel>` → `~/.dk/share/<rel>` → packaged copy. A file in the repo always wins.
5. **Offline and light by default.**
   - No network, API key, control plane, sqlite or per-project venv.
   - Hooks respond in < 80 ms; `init` finishes in < 1 s.
   - Jev and nudge are the only optional LLM calls.
6. **Main is the release.** `install.sh` installs `main`, stamped with its sha. There is no pin, certified channel or rc line.
7. **Connected is opt-in.** DK-OS functions live in `dkify-ops`, installed by `dkify connect`. The hosted runtime is an image, not local code. Core never imports either.
8. **Budgets are gates.** Size, time, file count and latency all fail the build when exceeded.

## 3. The split

```
┌─ dkify (core) ─ local, fast, native ───────────────────────────────────────────┐
│ install.sh → uv tool install (main@sha) → dkify setup → ~/.dk/share            │
│ report & verify:  tasks · graph · stage · task verify · tag check · jev · check │
│ render & sync:    skills/agents/hooks for claude · codex · omp; overrides win   │
│ build & install:  app harnesses · plugins · marketplaces · lock · catalogs      │
│ observe:          events.jsonl · tasks.jsonl · report · dashboard · watch · nudge│
│ Python ≥3.11 · one dependency (PyYAML) · target ≤ 8k lines · ~22 commands      │
└────────────────────────────────────────────────────────────────────────────────┘
            │ events.jsonl / tasks.jsonl (the only seam)
┌─ dkify-ops ─ local connector, installed by `dkify connect` ────────────────────┐
│ auth · enrolment · run sync (dk.run.sync.v2) · mesh · fleet · session naming   │
└────────────────────────────────────────────────────────────────────────────────┘
┌─ dkos-runtime ─ E2B template, dispatched by DK-OS ─────────────────────────────┐
│ OpenHands SDK driver `dk-hosted`: brief → spec → plan → tasks → analyze →       │
│ implement (waves, per-task worktree + conversation) → verify → branch → PR     │
│ same dkify skills (as a plugin) + dkify core CLI for every check               │
│ dk.execution.v3 · events v3 · Python ≥3.12 · pinned OpenHands                  │
└────────────────────────────────────────────────────────────────────────────────┘
```

**The repo stays thin:**

- `AGENTS.md`, and `CLAUDE.md` (`@AGENTS.md`).
- `.dk/config.toml`.
- `.dk/memory/`, `.dk/specs/`, `.dk/overrides/`.
- `.dk/dkify.lock`, only if plugins or harnesses are installed.
- `harness/<name>/`, if the app authors one.
- `.github/workflows/dk.yml`.
- Agent renders and `.dk/runs/` are gitignored (see D3). The target is **≤ 25 committed files**.

## 4. dkify core

### 4.1 Agent surfaces (one source → three agents)

| Surface | Claude Code | Codex | OMP |
|---|---|---|---|
| Context | `CLAUDE.md` → `@AGENTS.md` | `AGENTS.md` (block < 8 KiB, 32 KiB cap) | reads `AGENTS.md`; sticky tags and attribution in `.omp/RULES.md` |
| Skills | `.claude/skills/dk-*/` | `.agents/skills/dk-*/` | reads both folders; no third copy is written |
| Guards | `settings.json` hooks → `dkify hook …` (exit 2 blocks) | `.codex/hooks.json`, same schema; needs a one-time trust, so CI is the backstop | `.omp/extensions/dkify.ts` → `dkify hook …` |
| Workers | `.claude/agents/dk-worker.md` | `.codex/agents/dk-worker.toml` | `.omp/agents/dk-worker.md` |
| Lanes | subagent `model:` | agent `model` | `modelRoles` |

**The override is exact** because dkify resolves it at render time and writes one copy per agent. It cannot rely on the agents' own precedence rules:

- Claude Code lets a user-level skill beat a project skill.
- Codex shows both copies of a same-named skill.
- OMP picks the first one it finds, silently.

### 4.2 Config: one TOML file, layered

The layers, lowest to highest: `packaged` < `~/.dk/config.toml` < `.dk/config.toml` < `.dk/config.local.toml`.

The file holds agents, stack, gates, lanes, tags, jev, swarm, nudge, marketplace sources and dashboard settings.

- `dkify config` shows each value and the layer it came from.
- `dkify config get|set|unset|explain` reads and edits it.
- It is read with `tomllib`.

External formats stay YAML, exactly as specified: `harness.yaml`, `plugin.yaml` and `marketplace.yaml`. They are read with PyYAML (read-only; dkify never round-trip-writes a user's YAML).

### 4.3 CLI surface

```
setup · init · sync [--all|--check] · doctor · config … · check · connect
feature new
tasks [--json] · graph check|waves|blast|path|why · stage status|next|close
task begin|verify|abandon · swarm prepare|report|merge|status|abort
tag check|list · jev gate|coverage|kinds · hook <name>
report [review|log|issue] · dashboard [--serve] · watch pr|feature|ci|session · nudge
harness new|verify|add|update|eject|list · plugin add|update|remove|list|exec
marketplace new|validate|build|publish
```

About 22 top-level commands. Every one supports `--json`.

### 4.4 Skills

| Skill | Role | Helpers it calls |
|---|---|---|
| dk-constitution | project principles and conventions | `config` |
| dk-specify | write spec.md | `feature new` |
| dk-clarify | ask questions, record them under `## Clarifications` | — |
| dk-plan | write plan.md | — |
| dk-tasks | write tasks.md in the v3 grammar | `graph check` |
| dk-analyze | deterministic checks + **Jev coverage** + judged passes | `graph check`, `jev coverage` |
| dk-stage | stage-status.md | `stage` |
| dk-implement | in-session begin → work → verify loop | `task`, `tasks` |
| dk-swarm | **lead of a coordinated multi-agent swarm** (§4.7) | `graph waves`, `swarm`, `task verify` |
| dk-auto | specify → analyze in-session, with a checkpoint | all |
| dk-checklist | pre-merge checklist | `check` |
| dk-debug | find and fix problems | `report issue` |
| dk-taskstoissues | turn tasks into issues | `tasks --json` |
| dk-harness | author or extend an app harness | `harness new|verify` |
| lessons-learned | record and consult lessons | — |

Bodies are rewritten clean. Every one is linted for referenced paths and commands, history narration, `{{` (OMP runs Handlebars), and a size budget.

### 4.5 Ported behaviour (exact specs in `_research/native/features.md`)

**tasks.md grammar.** One parser.

```
- [ ] [⏸|⛔]? T012 [P] [US2] [needs:T004] [kind:code] [model:mid] [fallback:premium] Desc — `a.py`, `tests/test_a.py`
```

- Markers are only read outside backticks.
- Declared files come only from the clause after the *last* ` — `.
- ⏸ and ⛔ rows never run.
- Phases order the waves.

**Graph.** Computed on every call; nothing is stored between calls.

- Waves are built greedily, with no two rows touching the same file.
- It also reports cycles, blast radius, critical path, missing dependencies and declaration lint.

**Implement loop.** `task begin` → the agent works → `task verify`:

1. Take a snapshot.
2. Reject a "done" with no change, or one that left its declared outputs untouched.
3. Preflight the gates; a missing tool reports `gate_unavailable`.
4. Run the gates, scoped to the diff, with the policies `min_tests`, `max_skips` and `forbid_output`. Exit 127, a red result and a timeout are reported as three separate outcomes.
5. **Green:** commit only the task's paths, with a `Run-Id` trailer and attribution, then tick the row.
6. **Red:** save the attempt to `refs/dkify/attempts/…`, then roll back only what the task created. Protected paths are never touched, and the rollback refuses beyond 100 files or 100 MB.
7. Blockers use task-scoped ids.
8. One reader reports task state: landed, waiting (with the reason) or awaiting-merge. It stays under 0.5 s at 300 tasks.
9. Escalation goes **one lane up, never down**. Environment failures stop and write a blocker instead.

**Jev.** It is a negative filter and never approves anything.

- `gate` checks implements, completeness, scope and stubs, against the existing thresholds.
- `coverage` maps FRs to tasks (top-3 accuracy 98%).
- `kinds` feeds the lanes.
- It is one stdlib file calling OpenRouter over HTTP.
- Modes are `off`, `shadow` (the default when a key exists) and `enforce`.

**Stage.** `stage-status.md` records entry and exit gates, PR and merge sha, and the production-state table. The **Next action** line is always last and never empty, and `stage status --json` exposes it.

**Tags.** Enforcement is by `grep`, `command`, `file_exists` or `manual`; `manual` always reports SKIP.

- Exit codes: 0 pass, 1 violation, 3 no checks. Hooks map a violation to 2.
- CI treats 3 as failure once any tag is active.
- The flags DK-OS uses are kept: `--changed`, `--severity`, `--json`, `--format github`.

**Hooks.** All go through one entry, `dkify hook`, and respond in < 80 ms.

| Hook | Event | What it does |
|---|---|---|
| `plan-gate` | PreToolUse | exit 2 blocks the edit |
| `tag-gate` | PostToolUse | feeds any violation back to the agent |
| `brief` | SessionStart | injects `additionalContext` |
| `stop` | Stop | the nudge seam, §4.9 |
| `commit-msg` | git | attribution |

Contract tests use real payloads from all three agents.

### 4.6 Task log, review and dashboard

`.dk/runs/tasks.jsonl` (gitignored) gets **one line per task attempt**, whether it succeeded or failed. The `dk.task-attempt.v1` schema is frozen with a fixture:

```json
{"ts":"…","feature":"012-auth","task":"T012","attempt":2,"run_id":"…","agent":"claude","lane":"mid",
 "model":"sonnet","escalated_from":"fast","outcome":"done|gate_failed|blocked|env_failed|timeout|abandoned|awaiting_merge|merged",
 "gates":[{"name":"pytest","exit":0,"passed":true,"ms":8120,"log":".dk/runs/<run>/gates/pytest.log"}],
 "jev":{"mode":"shadow","verdict":"uncertain","implements":0.72,"completeness":"partial","flags":["stub:src/a.py"]},
 "files":["src/a.py"],"commit":"abc…","attempt_ref":null,"blockers":[],"duration_ms":94000,
 "wave":2,"swarm_run":"…","nudges":1}
```

**1. Review.** `dkify report review [--feature] [--since] [--md|--json]` reports on the whole run:

- first-pass rate, escalations, and the gate-failure histogram;
- **Jev vs gates agreement**: where Jev flagged work the gates passed, and where it passed work the gates failed;
- lane effectiveness, time per task, nudges sent, and blockers.

Two related reports:

- `report log` is the per-feature or per-session digest, pasteable into a PR.
- `report issue <run>` turns a failure bundle into an issue draft, with dedupe by signature. It is drafted only; a human files it.

**2. Dashboard.** `dkify dashboard` writes `.dk/runs/dashboard/index.html`: one self-contained standard HTML file with inline CSS and SVG and no CDN, plus `data.json`.

- `--serve` runs a localhost stdlib server that refreshes `data.json` every few seconds.
- It shows:
  - pipeline state, the current stage, and **Next action**;
  - waves with each task's status;
  - the live swarm board;
  - failures, with links to their logs;
  - Jev agreement, the nudge timeline, and blockers.
- DK-OS can serve the same page later from synced data, so there is one design.

**Capture on failure.** A failure writes `.dk/runs/<run>/`:

- full gate logs
- the diff at failure
- the argv
- the difference from the default config
- per-phase timings (spans)
- every retry attempt

Cap: 20 MB, keeping head and tail. Default mode is `failures`. `dkify report prune` enforces retention. Swarm lanes copy their run dir back into the main tree before their worktree is removed.

### 4.7 Coordinated multi-agent swarm (native, in session)

1. **Plan.** `graph waves --json`.
2. **Prepare.** `swarm prepare --wave N`:
   - stash the user's tree;
   - create worktrees **one at a time**;
   - run `worktree_setup`;
   - write each worker's brief.
3. **Dispatch.** The lead spawns N `dk-worker` subagents **in one message**, running in parallel. Each works inside its own worktree: `task begin`, then the work, then `task verify`. It then appends its result to `board.jsonl` and `tasks.jsonl`.
4. **Coordinate.** The lead reads the board and messages workers natively (SendMessage or IRC). A red task is re-dispatched **one lane up**; an environment failure becomes a blocker.
5. **Merge.** `swarm merge --wave N` merges **one lane at a time, in wave order**. A conflict aborts that lane and keeps its branch; nothing is auto-resolved. The tick goes in its own commit, then the stash is restored.
6. **Report.** Move to the next wave, or hand back a table.

`max_workers` defaults to 4. Claude agent teams are opt-in. Unattended swarms run on the DK-OS runtime (§6).

### 4.8 Watch

The watch command follows the dev-watcher brief:

```
dkify watch pr|ci|feature|session <target> [--until …] [--json] [--nudge]
```

**Rules, taken from the watcher and round protocol that worked:**

- Emit **one event block per state change**, never a stream.
- Record findings **per commit, never head-only** (the #450 lesson).
- Append every event to `.dk/runs/watch/<key>.jsonl`.
- The exit code encodes the terminal state, so a background caller is woken by the watcher rather than polling.

**Events:**

- `pr`: `checks_settled {head, merge_state, behind, failed[]}`, `review_finding {commit, path, line, title, severity}` for every commit, `merged`, `head_moved`.
- `feature`: task-state changes, new blockers, stage changes.
- `session`: idle, with no events for N minutes and no progress.

It uses `gh` and is written in about 150 lines.

### 4.9 Nudge: keep the project spooling

When the watcher or the Stop hook sees that work has stalled, dkify builds a **state packet**:

- stage, **Next action**, and the runnable tasks;
- the last failures and their log excerpts;
- CI and review findings;
- blockers;
- the last N events;
- the nudge history.

It then asks an LLM for **the single best next instruction**: specific and actionable, naming the command, file or task, and never inventing scope.

**Generator.** Set by `[nudge] via = "claude" | "codex" | "openrouter"`:

- The default is a one-shot, text-only, cheap call on the `fast` lane: `claude -p --bare --model haiku` or `codex exec`. It uses the subscription the user already has.
- The prompt is a versioned template in `share/` that projects can override.
- **It generates text only; it never runs tools.**

**Delivery, native first:**

| Where | How |
|---|---|
| **In session** | The `stop` hook returns decision:block with the nudge as its reason (exit 2), so the agent keeps going. This works on Claude, Codex and OMP (`session_stop`). |
| **Idle session, from outside** | `dkify watch session --nudge` resumes the agent's session headlessly (`claude -p --resume <id>`, `codex exec resume`, OMP RPC). If not verified in L0, the fallback is a notification plus a queued nudge that the next prompt's hook injects. |
| **DK-OS runtime** | `conversation.send_message(nudge)` |

**Safety rails. The nudge never:**

- fires when an active blocker requires a human, or when an exit gate needs sign-off;
- fires on a stage close;
- fires more than `max_consecutive` times (default 3) without progress, meaning a new commit, tick or passing gate. At that point it escalates to a human notification;
- fires more than `max_per_hour` times;
- fires after the user types `/dk-stop`.

Every nudge is logged with the packet hash, the text and what happened next, so `report review` shows whether nudges worked.

**Modes** (`[nudge] mode`):

- `off`
- `suggest` (the default): it prints and notifies.
- `auto`: it delivers automatically. This is on by default inside `/dk-swarm` and `/dk-auto`.

### 4.10 Plugins, app harnesses and marketplaces (kept, per the field guide and proposal)

The formats are carried over **verbatim** from specs 015 and 016 and PR #504 (details in `_research/native/plugins-harness.md`):

- `dk.app-harness.v1` (`harness.yaml`) and `dk.app-harness-cli.v1` (`--describe --json`, exit 0/1/2/3)
- `dk.plugin.v1`, `dk.marketplace.v1`, and `dk.lock.v1` with `kind` widened to `harness`
- the content hash: sha256 over sorted `relpath\0 u64be(len) bytes`
- command IDs `<name>-<verb>` (dashes, ≤ 64 characters, non-overlapping dash prefixes; `dk` reserved)
- owners `core`, `app:`, `plugin:`, `harness:`, version-free
- the `requires.dkify` range, including the explicit pre-release rule
- visibility `public` or `private`, plus `scope: customer:<slug>`, set per source, never per entry
- the **leak rule**: private content never leaves except to its own source
- immutable tags `<name>--v<semver>`

**Commands:**

| Command | What it does |
|---|---|
| `harness new <name> [--cli] [--verb …]` | Skeleton, validated before it is written. The no-write rule becomes "sync, render and verify never write under `harness/`". |
| `harness verify [--json]` | Schema, `requires`, renders match source, CLI `--describe`, CI-skip tokens. **Offline.** |
| `harness add`, `update`, `eject` | Marketplace harnesses. `eject` copies into `harness/<name>/`, changing the owner from `harness:` to `app:`. It is the only way to fork. |
| `plugin add`, `update`, `remove`, `list`, `exec` | All-or-nothing; the lock is written last. `exec` runs the plugin runtime in its own environment. |
| `marketplace new`, `validate`, `build`, `publish` | `validate` has codes MK001–MK016. `build` **generates native catalogs** (`.claude-plugin/marketplace.json`, read by Claude, Codex and OMP, plus `.agents/plugins/marketplace.json`), pinned by tag and sha, never for a customer scope. `publish` bumps the version, validates, commits, creates the immutable tag and prints the push command. |

**Extensions.** `harness.yaml` and `plugin.yaml` accept an optional `extensions:` mapping of namespace → mapping (e.g. `extensions.dk` for DK's verbs, schedules, dashboards, classification). dkify checks only its shape and that no secret is present; the owner validates the contents against its own schema. One manifest per harness, and `dkify harness verify` keeps working.

**Rendering.** One skill layout for all three kinds: `skills/<verb>/SKILL.md`. It is rendered to every agent by the same resolver as core skills, and the per-owner rendered-from record enables offline verify.

**Git and cache.**

- One hardened git module, carrying over the #504 lessons:
  - drop `GIT_*` and the askpass helper;
  - `protocol.ext.allow=never`, no hooks, fsck, low-speed limits, `--end-of-options`;
  - grammar-checked refs;
  - kill the whole process group;
  - classify stderr and never echo it;
  - try the user's credential helper, then `gh`.
- Source strings are refused for `http://`, `git://`, credentials, query strings, `ext::` or a leading `-`.
- The cache is content-addressed at `~/.dk/share/entries/<name>/<sha>/`, built with tmp + `os.replace`, re-hashed on use, and refuses symlinks and `.git` paths.
- Objects are read from a bare repo. There is no sparse checkout.

**Deferred:** the Plane plugin itself (after the `echo` and `hubspot` pilots), packs → private marketplace harnesses (D027), signing, and sandboxed plugin runtimes.

## 5. dkify-ops (local connector)

`dkify connect` runs `uv tool install dkify-ops`, authenticates, enrols the repo and sets `[ops] enabled`. Core discovers it through the `dkify.extensions` entry point and never imports it.

| # | Function | Contract |
|---|---|---|
| C1 | Auth | bearer token, `User-Agent: dkify/<ver>`, `X-DKOS-Org` slug confirmed via `/v1/session` (fail closed), keyring or 0600 file |
| C2 | Enrolment | projects → repositories → mesh project → fleet workspace → capabilities |
| C3 | Run sync | reads `events.jsonl` and `tasks.jsonl` → `dk.run.v2` → `dk.run.sync.v2` to `/v1/run-sync` (idempotent, durable queue); triggered by SessionEnd, CI or `dkify ops sync` |
| C4 | Mesh, fleet, session naming | `/v1/mesh/*` with an offline queue, heartbeat, namespace |
| C5 | Dashboard in DK-OS | posts the same `data.json` shape, so DK-OS renders the §4.6 dashboard |

The frozen contracts (`dk.run.v2`, `dk.run.sync.v2`) and the mesh and run-sync wire fixtures are copied **verbatim**.

## 6. dkos-runtime (OpenHands SDK on E2B: plan → spec → PR)

> **Detailed plan: [plan-runtime.md](plan-runtime.md)** (stages R0–R6, the dk-core store change, the v3 contract, DK-OS side). It supersedes the summary below where they differ.

**Image.** `ghcr.io/data-kinetic/dkos-runtime:<sha>` is our own build from `python:3.12-slim`. It is pinned by digest and wrapped in an E2B template (Template SDK, `fromImage`, 4 vCPU / 8 GiB, **no start command**, so per-run secrets are injected at `commands.run`).

It contains:

- pinned `openhands-sdk` and `openhands-tools`, with bytecode precompiled (cold import ~2 s);
- the dkify core wheel;
- the dkify skills packaged as a plugin;
- the `dk-hosted` driver;
- git, gh, uv and tini, plus Node only if the ACP backends are on;
- **the v2 `python -m dkify.execution` runner, kept for the dual-run period.**

**Driver.** `dk-hosted prepare|run|resume --request --root` runs a Python driver inside the sandbox, using `LocalWorkspace`. It needs no inbound port.

```
brief ─▶ specify ─▶ clarify(auto-answer, recorded) ─▶ plan ─▶ tasks ─▶ graph ─▶ analyze(loop ≤2 until no high)
      ─▶ implement: per wave, per task: worktree + fresh Conversation (skills plugin, lane profile)
                    Stop-hook gate (exit 2 while red) → driver re-runs `dkify task verify` itself
                    red → switch_profile one lane up; env failure → blocker; judge lane → run_goal verdict
      ─▶ merge wave (dkify swarm merge) ─▶ final judge over the full diff ─▶ push dk/<feature>/<run>
      ─▶ DK-OS opens a draft PR (sandbox token has no pull_requests scope)
```

**How it works:**

- **Each phase is a fresh conversation.** Afterwards the **dkify core CLI verifies** the output: tasks parse, no graph cycles, and tag check passes. These are the same reporting functions the local core uses.
- **Gates and tags come from the base revision**, so the agent cannot weaken them. Edits to `.github/` or to gate or tag files are refused before the push.
- **Backend:** the native OpenHands Agent through the DK-OS LiteLLM proxy, with a per-run key carrying a budget and a model allowlist. `acp:claude-code` and `acp:codex` can be chosen per request.
- **Events** are OpenHands callbacks mapped to `dk.execution.event.v3`, sent to `DK_EVENTS_URL` and scrubbed (no prompts, tool arguments or file contents). `tasks.jsonl` and `events.jsonl` go into the result as `dk.run.v2`.
- **Stalls** are handled by the same nudge logic: the driver sends the generated nudge with `send_message`.
- **Resume** works two ways:
  - **Durable:** a checkpoint commit at every phase and wave boundary.
  - **Fast:** E2B pause plus OpenHands `persistence_dir`.
- **Security:**
  - The E2B VM is the boundary.
  - Egress is limited to an allowlist: GitHub, PyPI, npm, the proxy and DK-OS.
  - The GitHub token is scoped to one repo with `contents:write` and no `workflows` permission.
  - Tokens are bound to the run.
  - OpenHands telemetry is off.
  - dkify skills are loaded from the image, not from the repo, which limits prompt injection.

**Contract `dk.execution.v3`** (additive; v2 stays frozen):

- **Request:** the v2 identity fields plus `pipeline{from,to}`, `input{brief|featureId,taskIds}`, `agent{backend,lanes,judge}`, `limits{budgetCents,maxWallSeconds,maxParallel}`, `gates{source:"base"}`, `delivery{mode:none|branch|pr,base,head,draft}`, `resume{checkpointSha,sandboxId,phase,wave}` and `runner{version,image,openhands}`.
- **Events v3:** run, phase, artifact, task, gate, judge, `llm.usage`, checkpoint, delivery, nudge, paused, heartbeat, error.
- **Result v3:** the v2 fields plus `phases[]`, `tasks[]` (`dk.task-attempt.v1`), `delivery{branch,headSha,prTitle,prBody}`, `runs[]`, `feature{graph,stageStatus}` and `checkpoint`.

**Migration from today's v2 runner:**

1. One image carries both runners, and capabilities advertise v3.
2. v3 shadows v2 from brief to tasks, with no delivery, behind a per-org flag.
3. v3 runs through implement with branch delivery.
4. v3 through PR becomes the default. v2 is kept for one major version.

`release/3.0` LTS (below) covers DK-OS until step 2.

## 7. Compatibility and versioning

- **`release/3.0` LTS** is cut in the old repo from #481 (it includes the W5 run-sync client). It keeps building the v2 runner image and takes only the fixes DK-OS asks for: exit-2 hooks, fail-closed CI, the attribution check and `--format github`. It is frozen once DK-OS runs v3.
- **Version number.** Harness authors already pin `requires.dkify: ">=3.1.0rc1,<4"`, so **v3 core ships as 3.5.0**, not 4.0 (D7).
- **Aliases kept for one version:** `upgrade` → `sync`, and the `tag check` flags DK-OS's CI uses.
- **`dkify adopt`** migrates a 3.x repo:
  - converts YAML config to TOML;
  - removes pristine copies (by known hashes) and moves edited ones into `.dk/overrides`;
  - removes `.dk/.venv`, sqlite and dormant blocks;
  - converts dotted IDs;
  - does all of it in one scaffold-only commit.

## 8. Capability map: what lands where

| Source item | v3 |
|---|---|
| **Field guide:** core, command/skill, agent target, lanes | core |
| Field guide: plugin, harness (repo-local and marketplace), marketplace, lock, manifest owner | **core** (§4.10) |
| Field guide: run, landed/waiting/awaiting-merge, gate/blocker/attempt ref | core |
| Field guide: capture bundle, watch | **core** (§4.6, §4.8) |
| Field guide: footprint 175 files → | ≤ 25 committed files |
| Field guide: test time < 8 min → | < 3 min |
| Field guide v4: structured everything | core (`--json` everywhere) |
| Field guide v4: capture-driven learning loop | **partial** (review report, nudge outcomes, lessons ↔ run ids) |
| Field guide v4: execution contract v3 | dkos-runtime |
| Field guide v4: native catalogs as a lane | core (`marketplace build`) |
| Field guide v4: signed provenance, org policy, missions, sandboxed plugin runtimes | later |
| **dkify.md baseline:** 29 essential items (hooks exit 2, fail-closed CI, tag truth, attribution, context truth, memory hygiene, plan gate, stage proof, waves, lanes, refinement) | core; see the ledger |
| dkify.md baseline: 32 nice-to-have | backlog |
| dkify.md baseline: 40 out of scope (DK-OS CI governance, GitHub objects as files, telemetry) | DK-OS's own plan / dkify-ops |
| **Owner asks:** Claude + Codex native (+ OMP) | §4.1 |
| Owner asks: easy config | §4.2 |
| Owner asks: no distributor | removed entirely |
| Owner asks: keep Jev + analyze | §4.5 |
| Owner asks: coordinated swarm | §4.7 |
| Owner asks: CLI emits | principle 2 |
| Owner asks: task success log → review + dashboard | §4.6 |
| Owner asks: watcher + LLM nudge | §4.8–4.9 |
| Owner asks: plugins + harness building | §4.10 |
| Owner asks: DK-OS runtime on OpenHands/E2B | §6 |
| Owner asks: install.sh + central + override | §3, principle 4 |

**Removed from core:**

- distributor/dkd, routing and prices
- the headless `implement run` / `swarm run` / `auto run`
- the v2 execution worker (lives only in the image)
- store, sqlite, telemetry
- packs; Plane in core
- pins, launcher and release channels
- the per-project venv, refinement certificates and graph fingerprints
- doctor's 64 codes (about 15 checks remain)
- goose (it can be re-added in about a day)

## 9. The build harness (how Lazarus finds issues and proves fixes)

1. **Acceptance suite** (black box). It runs `install.sh` from the working tree into a throwaway `UV_TOOL_DIR` and `HOME`.
   - **Fixtures:** empty, Node/pnpm, Python, **uv workspace**, Go, and an existing repo with its own AGENTS.md, CI and commitlint.
   - **Asserts:** exit 0, the time and file budgets, idempotence, `sync --check` clean, atomic failure, and no sockets opened.
2. **Budgets:**
   - init < 1 s, hook p95 < 80 ms, `--version` < 60 ms
   - `tasks` < 0.5 s at 300 rows
   - core ≤ 10.5k lines (plugins and harness building included), tests < 3 min
   - AGENTS block < 8 KiB
   - dashboard HTML < 200 KB
3. **Contract fixtures:**
   - hook payloads from Claude, Codex and OMP
   - `dk.task-attempt.v1`, `events.jsonl`
   - all six plugin and harness schemas, the content hash vectors, the lock
   - `dk.execution.v3`
   - the DK-OS wire fixtures, copied verbatim
4. **Skill lint and override conformance,** on every agent surface.
5. **Watcher fixtures:** recorded `gh` output, including findings on non-head commits (the #450 regression).
6. **Nudge evals:** about 20 recorded state packets with a rubric (specific, actionable, in scope, never invents work) scored by the judge lane. The guard rails are tested for blockers, sign-off, caps and `/dk-stop`.
7. **Agent end to end** (nightly or on demand): `claude -p`, `codex exec` and `omp -p` each run specify → implement on a toy brief. The runtime runs the same brief in E2B, through to a branch.
8. **Capability ledger** (`capabilities.toml`): each row in §8 maps to its proving tests, and a stage closes only when its rows are green.

**Dogfooding** starts at L3: dkify-v3 builds itself with its own skills, hooks, task log, dashboard and nudge.

**Method:** one stage = one PR, with the acceptance suite green and an independent review agent. Bulk porting fans out to parallel worktree agents, run as a Workflow if you opt in.

## 10. Stages

| Stage | Name | Delivers | Exit gate |
|---|---|---|---|
| **L0** | Spikes | one verdict page each, listed below | verdicts written; design adjusted |
| **L1** | Skeleton + harness | stdlib CLI (lazy), NDJSON emitter, `install.sh` (main + sha), acceptance suite, budgets, ledger, CI | CI green; budgets enforced |
| **L2** | Config, init, sync, share, override | TOML layering; `setup`; the resolver; atomic `init` on all fixtures; `sync` (re-detects stack, guards hand edits, `--all`); renderers for three agents; truthful AGENTS block | ≤ 25 files, < 1 s on all fixtures; overrides win |
| **L3** | Skills | 15 bodies, dk-worker for three agents, skill lint; dogfooding begins | e2e specify → tasks on Claude and Codex |
| **L4** | Guards | `dkify hook` plan-gate, tag-gate, brief, stop (stub), commit-msg; Claude, Codex and OMP wiring | exit-2 blocks on all three; p95 < 80 ms |
| **L5** | Tasks, graph, analyze, Jev | parser, `tasks`, `graph`, dk-analyze, `jev` | the 27-case state table; Jev shadow logs |
| **L6** | Implement loop + task log | `task *`, gate presets (python, uv workspace, ts, go), attempts, scoped rollback, blockers, escalation, **`tasks.jsonl`**, capture on failure | e2e: red rolls back, green commits; rollback-safety tests |
| **L7** | Stage + auto | `stage *`, dk-stage, dk-auto checkpoint | a cold resume from stage-status alone |
| **L8** | Coordinated swarm | `swarm *`, board, dk-swarm lead, workers on three agents | 2 waves × 4 tasks on Claude and Codex; an injected conflict aborts cleanly |
| **L9** | Observe | `report review|log|issue|prune`, **dashboard** (static + `--serve`), `watch pr|ci|feature|session` | the #450 watcher fixture; the dashboard renders fixture logs |
| **L10** | Nudge | state packet, generator (claude, codex, openrouter), stop-hook delivery, session resume, rails, logging | nudge evals green; rails tests |
| **L11** | Plugins, harness, marketplace | hardened git module; cache; `harness new|verify|add|update|eject`; `plugin *`; lock; `marketplace new|validate|build|publish`; native catalogs; leak rule; `echo` + `hubspot` pilots | schema and hash vectors; offline verify; the catalog installs natively in Claude and Codex |
| **L12** | CI, tags, memory, attribution | fail-closed `dk.yml`, `check`, tag exit codes, lessons cap | every essential baseline item green |
| **L13** | Adopt + cutover | `dkify adopt`; pilot on hydrogen, then dk-data (app harness), then the old dkify; v3 → `data-kinetic/dkify` main as 3.5.0; old repo → `release/3.0` | pilots green |
| **C1–C5** | dkify-ops | auth, enrolment, run sync, mesh/fleet/naming, dashboard sync | DK-OS fixtures pass byte for byte |
| **R1–R5** | dkos-runtime | R1 image + template; R2 driver phases specify → analyze; R3 implement waves, gates, judge, nudge; R4 delivery (branch → DK-OS PR), events and result v3; R5 dual-run with v2, then default | staging: brief → draft PR on a fixture repo |

**L0 spikes:**

1. **Claude skills:** rendered project skills vs a plugin; the `extraKnownMarketplaces` format.
2. **Codex skills:** same-name skills; hook trust; per-agent `model`; Codex's plugin manifest path; whether a Claude-format catalog's sha pins are honoured.
3. **OMP:** a blocking `dkify.ts` extension; no duplicate-skill shadowing.
4. **Workers:** a Claude subagent, a Codex agent and an OMP task each confined to an absolute worktree path, with 4 running in parallel.
5. **Nudge delivery:** Stop-hook continue on all three agents; resuming an idle session headlessly; the rail behaviour.
6. **Jev:** raw OpenRouter HTTP reproducing the noul/choice outputs.
7. **Startup:** a stdlib CLI with lazy imports < 60 ms.
8. **OpenHands in E2B:** cold start, `LocalWorkspace` driver, a Stop-hook gate, `switch_profile`, the LiteLLM proxy, an ACP backend.

**Rough effort** (a lead plus parallel agents):

| Stages | Estimate |
|---|---|
| L0 | 1–2 days |
| L1–L4 | ~1 week |
| L5–L8 | ~1 week |
| L9–L10 | 3–4 days |
| L11 | ~1 week |
| L12–L13 | 3 days |
| **Core total** | **≈ 4–5 weeks** |
| dkify-ops | ≈ 1 week |
| dkos-runtime | ≈ 2–3 weeks, in parallel with L9 onwards |

## 11. Decisions for the owner

| # | Decision | Recommendation (alternatives) |
|---|---|---|
| **D1** | Core language | **Python ≥3.11, with PyYAML as the only dependency** (Go or Bun rewrites) |
| **D2** | Config | **One `.dk/config.toml`, layered.** Plugin and harness formats stay YAML, as specified (keep all YAML) |
| **D3** | Agent renders in the repo | **Gitignored; `dkify sync --all` on install/update; `commit_renders = true` per repo when cloud agents need them** (committed; native plugins only) |
| **D4** | Repos | **`dkify` (core), `dkify-ops` (connector), `dkos-runtime` (image + driver)** (one ops monorepo holding the connector and runtime) |
| **D5** | DK-OS during the rebuild | **`release/3.0` LTS from #481, fixes only** |
| **D6** | Cutover | **dkify-v3 becomes `data-kinetic/dkify` main; the old tree becomes `release/3.0` plus an archive** |
| **D7** | Version | **3.5.0**, which keeps `<4` harness pins valid (4.0.0 and bump every `requires`) |
| **D8** | Jev | **`shadow` when an OpenRouter key exists, else `off`** |
| **D9** | Nudge | **`suggest` by default; `auto` inside `/dk-swarm` and `/dk-auto`; generator = the agent CLI one-shot on the fast lane** (always auto; OpenRouter only) |
| **D10** | Native catalogs | **Generated for public and org-private sources, never customer scope; doctor warns on double install** (public only) |
| **D11** | One skill layout for plugins and harnesses (`skills/<verb>/SKILL.md`) | **Yes**, decided before the hubspot/google tags |
| **D12** | `harness new` writes under `harness/` | **Yes**; the no-write rule applies to sync, render and verify |
| **D13** | Runtime agent backend | **Native OpenHands Agent via the DK-OS LiteLLM proxy; ACP Claude/Codex per request** (ACP by default) |
| **D14** | Who opens the PR | **DK-OS, with its App token; the sandbox only pushes a branch** (`gh pr create` in the sandbox) |
| **D15** | Agents at launch | **Claude, Codex, OMP**; Claude agent teams opt-in |
| **D16** | Task log retention | **`.dk/runs/` gitignored; tasks.jsonl kept 90 days; failure bundles 60, success 14** |

## 12. Research appendix (condensed)

**Claude Code:**

- **Skills:** user beats project, and plugins are namespaced, so dkify renders the override.
- **Hooks:** PreToolUse exit 2 blocks. PostToolUse exit 2 feeds back to the agent. **Stop and SubagentStop exit 2 or `decision:block` keep the agent going** (this is the nudge seam).
- **Subagents:** `model`, `tools`, `isolation: worktree`, `SendMessage`. Agent teams are experimental.
- **Headless:** `claude -p --bare --resume`.

**Codex:**

- **Context and skills:** AGENTS.md from the repo root down to the current directory, 32 KiB cap. `.agents/skills`, where same-named skills do not override each other.
- **Plugins:** they can also be read from `.claude-plugin/marketplace.json`.
- **Hooks:** the Claude schema, where exit 2 blocks and `Stop` with `decision:block` continues. Hooks need trust.
- **Agents:** `.codex/agents/*.toml`.
- **Headless:** `codex exec --json`, `exec resume`.

**OMP** (oh-my-pi 18.4.2):

- **What it reads:** AGENTS.md, CLAUDE.md, `.claude/skills`, `.agents/skills`, and Claude catalogs.
- **Guards:** TypeScript extensions: `tool_call` block and `session_stop` continue (capped at 8).
- **Subagents:** the `task` tool with isolation.
- **Headless and pinning:** `-p --mode json`, RPC. Pin the version.

**OpenHands SDK** (1.49.6, MIT, Python ≥3.12):

- **Size:** ~300–500 MB.
- **API:** Agent and Conversation (persistence), `LocalWorkspace`, `LLMProfileStore`/`switch_profile`, hooks in the Claude contract, `run_goal` judge, `ACPAgent`.
- **E2B:** there is no official E2B workspace, so we use an in-sandbox driver.

**E2B:**

- **Templates:** Template SDK `fromImage`. The start command is snapshotted, so secrets go in at `commands.run`.
- **Networking:** `getHost` exposes a port if needed. `allowOut`/`denyOut` control egress.
- **Lifetime:** pause/resume, 24 h on Pro.
- **Cost:** about $0.17/h at 2 vCPU/4 GiB.
