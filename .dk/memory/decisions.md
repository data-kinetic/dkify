# Decisions

> Key architectural choices that affect future work. Newest first.
> Format: ID, title, date. Then Context, Decision, Rationale, Tags.
> Only record decisions that a future developer or AI session needs to know about.

## D001 — Telemetry payload is the scrubbed `dk.run.v1` record, no new wire schema (2026-09-03)

**Context**: The exporter must validate every payload before egress (FR-009) and the
payload must be a total whitelist (FR-005). The committed `schemas/dk.run.v1.json`
already exists.
**Decision**: The outbound payload IS the `dk.run.v1` document scrubbed in shape
(fields kept/emptied/rebuilt so it still validates). `remote_hash` is not a payload
field — it rides in the outbox meta sidecar and span attributes (schema has
`additionalProperties: false`).
**Rationale**: "Validated against `schemas/dk.run.v1.json`" then means exactly what it
says; one contract, no second copy to drift. Alternative `dk.telemetry.v1` rejected as
a divergent second contract.
**Tags**: `[PRIVY]`, `[ZVAL]`, `[VERSN]`

## D002 — Accept shallower core-ledger spans; `dk.gate` from `Run.gates` (2026-09-03)

**Context**: `docs/telemetry.md`'s event→span mapping was written against the vendored
distributor, not the core ledger; neither emits `tool_call`/`gate_end`. Spec US-8/A-3
asked to choose between thin true spans and enriching the transcript hot path.
**Decision**: Accept shallower spans — root `dk.run` span + one `dk.gate` span per
`GateResult`, projected from `Run.gates`, never from transcript events. The mapping doc
is corrected in the same change (SC-013).
**Rationale**: A thin true tree beats a rich invented one; the hot path stays untouched.
**Open question**: flipping to deeper spans (enriching the transcript hot path) remains
possible but would trade NFR-002 hot-path risk for trace depth — a product call, not a
code fix. Spec markers closed by T028 (2026-09-06); the source plan's §7.2 marker no
longer stands.
**Tags**: `[VERSN]`, `[PRIVY]`

## D003 — Outbox + detached flush; egress never in-process (2026-09-03)

**Context**: NFR-002/FR-010 — a hung telemetry endpoint must never delay, fail, or
alter a dkify command.
**Decision**: At command end the exporter writes `.dk/telemetry/outbox/<run_id>.json`
(+meta sidecar) and spawns `dkify telemetry flush --quiet` detached
(`start_new_session=True`). Backoff `1m → 5m → 30m → 2h → 12h`, 8 attempts, then
`outbox/dead/` + one log line. `DK_TELEMETRY=0` suppresses everything including the
spawn (SC-009).
**Rationale**: Command latency independent of the network; delivery at-least-once but
replay-safe via `Idempotency-Key: run_id` (harness) and a deterministic projection.
**Tags**: `[DETCH]`, `[BRKR]`, `[IMMUT]`

## D004 — Hand-rolled payload validator; `jsonschema` stays dev-only (2026-09-03)

**Context**: FR-009/SC-008 require schema validation before egress, but `pyproject.toml`
deliberately keeps `jsonschema` dev-only ("the export must not put a validator in the
runtime dependency set").
**Decision**: `telemetry/validate.py` implements `validate_payload()` by hand
(precedent: `src/dkify/packs/validate.py`). Tests prove it agrees with real
`jsonschema` against `schemas/dk.run.v1.json` on real records (dual validation).
**Rationale**: Egress validation must run in the installed wheel, where dev deps do not
exist. Promoting `jsonschema` to runtime deps would break the declared trade.
**Tags**: `[ZVAL]`, `[PRIVY]`

## D005 — Doctor warns (not refuses) on out-of-org remotes; DK045 explains telemetry state (2026-09-03)

**Context**: Spec US-7 open question — warn vs refuse when telemetry is on for a repo
whose git remote is outside known orgs. FR-013 also requires a plain explanation of why
`telemetry.otlp.enabled` is false while dk-alchemy#1597 is open.
**Decision**: New doctor code **DK045**: warn-level for out-of-org remotes (design as
written); informational finding stating plainly why OTLP stays off until #1597. Flipping
to refuse is a one-line change if product overrules — recorded as an open question.
**Rationale**: The security posture is about what leaves the machine (whitelist), not
which repo sends; refusal would block legitimate out-of-org repos.
**Tags**: `[PRIVY]`, `[AUDIT]`

## D006 — Harness events probe-gated; never built against a nonexistent sink (2026-09-03)

**Context**: FR-017/SC-012 — `events.py` must merge only when the live route
`POST /orgs/:orgId/harness/runs` exists (401, not 404). Verified 2026-09-03: it 404s.
**Decision**: `events.py` ships unwired behind `probe_harness_runs()`; no harness events
are emitted until the probe passes. The carbon monorepo delivers the route.
**Rationale**: Building against a 404 sink is the exact failure the source plan forbids.
**Tags**: `[BRKR]`, `[VERSN]`

## D007 — Telemetry credentials join the existing `~/.dk/credentials.json` store (2026-09-03)

**Context**: FR-015/A-4 — credentials must live outside the project directory, in a
second store, never under `.dk/`.
**Decision**: `src/dkify/auth.py` gains a second key namespace in `~/.dk/credentials.json`
(0600) for the OTLP HTTP basic-auth pair; the Carbon Clerk bearer uses the existing
profile. No new file; `DK_API_TOKEN` env still wins for CI.
**Rationale**: One credential store with established `[NOLOG]` posture; `.dk/` is
designed to be committed, so credentials can never sit there.
**Tags**: `[NOLOG]`, `[PRIVY]`

## D008 — Tag activations for phase7-telemetry (2026-09-03)

**Context**: /dk.plan reviewed the Available tags against the spec and the actual CI
gates (pytest only — no mypy/coverage gate, so `[TYPED]`/`[TESTE]` stay Available).
**Decision**: Activated `[NOLOG]`, `[IMMUT]`, `[BRKR]`, `[ZVAL]`, `[AUDIT]`, `[VERSN]`;
added two project tags — `[PRIVY]` (total-whitelist projection) and `[DETCH]`
(out-of-process egress). Each has a named test as enforcement.
**Rationale**: Every activated tag has a writeable CI test (tags discipline);
`[PRIVY]`/`[DETCH]` encode constraints no starter tag covered.
**Tags**: see Active Tags table in `tags.md`

## D009 — goose result-channel fix (dkify#27) rides along in M0 (2026-09-03)

**Context**: The goose integration never instructed the agent to write `dk.result.v1`,
so headless runs recorded `result_channel: "none"` and autonomous phases could not
chain. Telemetry's whitelist test must tolerate `none`/`sentinel` (US-9/SC-010).
**Decision**: Commit the already-implemented fix (goose recipe `REPORTING_BLOCK` +
`dk_result_path` param + regression test) as the feature's first change; the projection
handles all four result channels regardless.
**Rationale**: Same ledger surface as phase 7; small, self-contained, unblocks goose
phases today.
**Tags**: `[VERSN]`

## D010 — Upgrade/init/doctor adoption repairs (dkify#26) precede telemetry (2026-09-03)

**Context**: US-1/2/3 — real repos with an existing `.dk/` cannot adopt current dkify
scarolding without a hand-copied backup; `--adopt` dead-ends without `config.yaml`.
**Decision**: M1 ships before the telemetry core: `upgrade --adopt` seeds a minimal
config + manifest (or exits with a diagnosis naming files + next command); `init
--force` lists and backs up non-scaffold files into `.dk/.upgrade-backup/NNN/` before
writing; doctor's adopt guidance distinguishes "pre-manifest project" from "not a dkify
project".
**Rationale**: Zero external dependencies, unblocks real repos today, exercises the
scaffold test surface; source plan §5 orders it first.
**Tags**: `[AUDIT]`, `[PRIVY]`

## D011 — Track the operating `.dk/` state; stop blanket-ignoring it (2026-09-05)

**Context**: A blanket `.gitignore` entry excluded the entire `.dk/` tree, and nothing
under it was tracked (`git ls-files .dk/` → 0). A `dk.swarm` worker runs in a git
worktree — a clean checkout of HEAD — so it had no `.dk/commands/*.md` to resolve, no
specs, no memory, no scripts, and every worker failed at dispatch with "command file
missing".
**Decision**: Remove the blanket `.dk/` ignore; keep the scaffold's specific
`GITIGNORE_ENTRIES` (`.dk/runs/`, `.dk/graph/`, `.dk/telemetry/`, venvs, caches,
credentials — genuinely local/derived state). Track the operating state — `commands/`
`specs/` `memory/` `scripts/` `templates/` `make/` `pipelines/`, `config.yaml`
`gates.yaml` `models.yaml` `tags.yaml` `extensions.yml` `manifest.json` `github-ci.yml`,
and the generated agent-context files (`AGENTS.md`, `.goosehints`, `.goose/`).
**Rationale**: Swarm worktrees and CI both need the operating state present in HEAD;
CI's own upgrade test already treats these paths as committed files (`V1_ONLY`). Tracking
specs/tasks/stage-status is also required for the stage close contract (PRs must contain
them).
**Tags**: `[SCAF]`, `[SWRM]`

## D012 — T006 no-op swarm worker recovered inside T009 (B001) (2026-09-05)

**Context**: T006's swarm worker (run 2026-09-05T16-21-04Z) was recorded `outcome: done`
with zero artifacts — no commit, no files touched, `result_channel: none` — and the wave
table showed it ✓ (a no-op branch merges cleanly). T009 declared `[needs:T004,T006]` and
found `validate_payload()` absent.
**Decision**: Recover T006's work inside T009's worker — implement `validate_payload()`
per the pinned contract with the dual-validation proof — rather than re-running T006.
Recorded as blocker B001; ledger attribution for `validate.py`/`test_telemetry_schema.py`
lands in T009's commit.
**Rationale**: Kept the stage unblocked and the tree green with one recovery; the
attribution anomaly is explicit and tracked.
**Tags**: `[SWRM]`, `[VERIF]`

## D013 — One shared "real diff" predicate; deferred/blocked tasks keep their commit (2026-09-08)

**Context**: G1 — T006/T013/T019 agents completed the code half of their task, reported
`deferred`, and the scoped rollback deleted the completed half (009 delivery).
**Decision**: `_PIPELINE_ARTIFACT_DIRS` becomes public `PIPELINE_PATHS` with
`real_diff()`/`is_pipeline_path()`; on deferred/blocked with a real diff,
`implement_task` commits ONLY the non-pipeline files (no tick, no gates) and records
`deferred` + `commit_sha`; no diff → no commit; the rollback call on the defer path is
removed (it was the work-loss bug).
**Rationale**: One predicate serves both the preserve path (FR-001) and the reject path
(FR-005), so they cannot disagree; gates are meaningless against an open external blocker
(Q2).
**Tags**: `[IDMPT]`, `[TESTE]`

## D014 — Blocker notes are written by the harness, not trusted to the agent (2026-09-08)

**Context**: G2 — T006's result claimed "recorded as blocker B001" while
`memory/blockers.md` was empty; humans re-derived blockers from result JSON.
**Decision**: `Run` gains a `blockers` field, `run_headless` copies `result.blockers`
into it, and the deferred/blocked path calls `record_blockers()` — idempotent append by
`B\d+` identifier to `.dk/specs/<feature>/memory/blockers.md`, a `PIPELINE_PATHS` prefix
that scoped rollbacks already protect.
**Rationale**: The harness writing the file beats hoping a model wrote it in the right
place; identifier-keyed append makes resume duplicate-free (FR-004).
**Tags**: `[IDMPT]`, `[TESTE]`

## D015 — Empty code "done" is rejected before tick/commit; whitelist is per-row `[docs]` (2026-09-08)

**Context**: G3 — T024's "done" touched only tasks.md; gates passed vacuously and a
false done polluted the ledger.
**Decision**: In the `done` branch, if the touched set is non-empty, all pipeline-only,
and the row lacks a `[docs]` marker (or a declared backtick output path is absent from
the touched set), record ledger outcome `rejected` and `rollback_scoped` — before any
tick or commit (Q5). The `[docs]` marker is per-task in tasks.md, never global.
**Rationale**: Rejection before the ledger/tree is polluted; a per-task explicit marker
cannot launder a code task.
**Tags**: `[TESTE]`

## D016 — Resume reads "landed" from the ledger, never from the `[x]` tick (2026-09-08)

**Context**: G5/Q3 — a deferred task is never ticked, so a resume that filtered on
`[x]` would re-execute it; the field notes' interrupted batch ended `no_result` and read
like a failure.
**Decision**: A task is landed iff the ledger holds `kind == "task"` with this feature
and outcome ∈ {`done`, `deferred`, `blocked`}; `index.jsonl` rows gain `task_id` and
`feature` so the query is a line-scan. `implement_feature` filters landed tasks after
`--task`/`--stage` filtering, and a KeyboardInterrupt finalizes the parent as
`interrupted` with an explicit resume line (FR-009/FR-010).
**Rationale**: The ledger is already declared the record; no marker-syntax churn, no
double execution.
**Tags**: `[IDMPT]`

## D017 — Agent context rides the `arguments` string; G6 is tests + docs only (2026-09-08)

**Context**: G4 needs the ledger state in the agent's context; G6 needs declared
dependencies to constrain waves. Two separate questions, one discipline.
**Decision**: (a) `implement_task` injects the ledger task-state summary as a block in
the `arguments` string (`<feature> <task_id>` + `Task state (ledger): …`) — no adapter
changes, no scratch files. (b) No graph engine changes: `[needs:]` edges already order
`waves()` and `GRAPH-MISSING-DEP`/`GRAPH-CYCLE` already diagnose invalid declared edges —
the work is pinning tests plus delegation-table wording (Q4).
**Rationale**: (a) visible to every agent via `$ARGUMENTS`, testable at the FakeAgent
seam; (b) replacing working machinery to prove it works is the wrong order.
**Tags**: `[TESTE]`

## D018 — Tag activation for 002-conductor-finalization (2026-09-08)

**Context**: The feature adds constraints the active tag set did not name.
**Decision**: Activate `[IDMPT]` (no task executed twice, idempotent blockers append, no
empty commits — enforced by `test_implement_engine.py::test_resume_rerun_skips_landed_tasks`
et al.) and `[TESTE]` (FR-015: every pipeline change ships with its unit tests — enforced
by the `test_implement_engine.py` suite).
**Rationale**: Both constraints are test-enforced, which is the bar for a tag. Left in
Available: `[TYPED]` (no strict checking in this repo's suite), `[DRYBK]` (no new
destructive operation in scope).
**Tags**: `[IDMPT]`, `[TESTE]`

## D019 — Per-repo sqlite store as source of truth (2026-09-08)

**Context**: Telemetry was a file ledger with OTLP off; mesh used markdown under
`~/.dk-mesh/` or a shared GitHub clone; distributor scores were JSON files. Remaining
work and errors were not queryable in one place.
**Decision**: `.dk/dkify.sqlite` is the per-repo source of truth. Schema ships via
init/upgrade; live data stays in the checkout; `dkify store serve --tailscale` exposes
it on the tailnet (not Funnel). Mesh `on-sqlite` is a new backend; `on-git`/`on-http`
remain. Distributor `routes.planner` + `--plan-first` then cheaper workers; weekly
`dkify models review` writes the scorecard into the same DB.
**Rationale**: One local query store without a shared GitHub tenant or OTLP tenancy.
No new runtime deps (stdlib sqlite3 + http.server).
**Tags**: `[PRIVY]`, `[TESTE]`, `[VERSN]`

## D020 — Scaffold/install commits are clean-scoped; own-work is excluded to its own branch (2026-09-09)

**Context**: After the store (#53) and conductor-outcome (#56) PRs, the working tree still
carried unrelated in-flight work (`setup-runtime.sh` python-floor fix, telemetry
`.gitignore` hunks, the `dk.state` plan) alongside genuine scaffold bookkeeping (an
untracked generated `Makefile`, `uv.lock`, a config `version` bump, and a re-rendered
manifest). Mixing them made the scaffold commit unreproducible and left `git status` dirty.
**Decision**: Scaffold/install commits contain ONLY the files dkify owns. Unrelated
own-work is moved to a `wip/` branch and never mixed in; the exclusion is now a standing
principle (`.dk/memory/principles.md` Rule 7). The generated root `Makefile` (manifest
records it as `generated`) and the in-sync `uv.lock` are part of the install state and are
committed; the own-work files travel on `wip/scaffold-own-work`.
**Rationale**: A scaffold commit anyone can re-apply from a clean clone, and a clean
`git status` on main, are worth more than a commit that happens to sweep up a half-finished
feature next to the install files.
**Tags**: `[GITOP]`, `[VERSN]`

<!-- Next ID: D021 -->
