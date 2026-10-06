# Decisions

> Key architectural choices that affect future work. Newest first.
> Format: ID, title, date. Then Context, Decision, Rationale, Tags.
> Only record decisions that a future developer or AI session needs to know about.

## D026 — Record authority is declared PER RECORD TYPE: SQLite for runs, JSONL for the rest (2026-09-20)

**Context**: 009's open question D-A, deliberately left undecided through Phases 1-4 so
that no phase would foreclose it by accident. `ConfigFile.record` has carried each
append-only record type's name and *no* authority since Phase 1, waiting for this.
Three types are affected: `dk.run.v1` (`.dk/runs/`), `dk.session.v1`
(`~/.dk/sessions.jsonl`), `dk.telemetry.sent.v1` (`.dk/telemetry/sent.jsonl`).

**Decision**: There is no single answer, and asking for one was the error in the
framing. Authority is declared per record type, on the registry entry:

- **`dk.run.v1` → SQLite.** `run.json` and `index.jsonl` are projections.
- **`dk.session.v1` → JSONL.** The file is the record.
- **`dk.telemetry.sent.v1` → JSONL.** The journal is the record.

Each direction gets exactly one writer, and the reverse direction is a repair tool
that says so — the same re-scoping T058 applies to `ingest_work()`.

**Rationale**: The code had already chosen, in opposite directions, and nobody had
written it down — which is the "two authorities and no declaration" state the Phase 1
note warned about, found to be worse than that note assumed.

For runs, SQLite is already load-bearing and says so in its own error messages:
`ledger/store.py` refuses an archive fallback when the SQLite index read fails, tells
the operator to run `dkify store recover`, and `repair_projections` regenerates
`run.json` and `index.jsonl` "from canonical SQLite rows". Meanwhile
`store/runs.py:ingest_file_runs` backfills SQLite *from* those same files. Both cannot
be right. Declaring SQLite authoritative ratifies the claim that already carries
weight and demotes the backfill to repair, rather than inventing a third arrangement.

For sessions, the writer decides it. `~/.dk/sessions.jsonl` is appended by a
SessionStart bash hook whose own header states the constraints: it must never block a
session start, it must record lineage mechanically rather than trust a session's
self-report, and it must survive a session that dies abruptly. A hook that has to work
before the project's venv is guaranteed cannot open a SQLite transaction; append-only
JSONL survives a partial write, which a b-tree does not.

The earlier guess — "hooks append JSONL, a reprojection owns the SQLite side" — reads
well and is wrong for runs, where nothing appends from a hook and SQLite is already
canonical. Per-type is not a failure to decide; it is the decision, because the two
record types have different writers with different constraints.

**Consequences**: `ConfigFile` gains `authority`, non-null wherever `record` is set,
with a test that pins that pairing so a future record type cannot be added without an
answer. `ingest_file_runs` is documented as a repair tool.

**Tags**: `[VERSN]`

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

## D021 — A blocker with no parseable status is ACTIVE (2026-09-09)

**Context**: `runtime/result.py:118` downgraded `done` → `blocked` whenever the `blockers`
array was non-empty, discarding verified work from agents that documented a blocker they
had resolved themselves (dkify#58, hit twice in one run). Separately, `str(b)` stringified
structured blockers into a Python dict repr, destroying the `status` field before anything
could read it.
**Decision**: Parse structured blockers before stringifying; downgrade only when at least
one blocker is ACTIVE. A blocker reported as a bare string carries no status and is treated
as **active**. Resolved blockers are still recorded to `blockers.md` for provenance.
**Rationale**: The conservative reading keeps the anti-rubber-stamping guard the original
code was written for, and changes nothing for agents reporting prose blockers today. The
cost is that an agent must use the structured form with `"status": "Resolved"` to keep its
`done` — documented in the agent-facing reporting template rather than left to be
discovered.
**Tags**: `[ZVAL]`, `[TESTE]`

## D022 — Rollback warns always, refuses above a threshold, `--force-rollback` overrides (2026-09-09)

**Context**: dkify#55. `rollback_scoped` — itself the fix for the feature-002 SEV-1 —
deletes every pre-existing untracked file, because `changed_files(root, sha)` runs after
`reset --hard` and cannot distinguish task-created from pre-existing. Reproduced: an
untracked data dir and the whole `.claude/` tree deleted by an unrelated task's rollback.
The same mis-scoped set also feeds the deferred commit (committing unrelated files), the
empty-`done` rejection (defeating it), and `run.files_touched`.
**Decision**: Primary fix is a pre-dispatch snapshot of the untracked set, taken beside
`pre_sha`, scoping the rollback, `real_diff` and `files_touched`. PLUS a second independent
guard: always print the set about to be deleted; above 100 files or 100 MB (config-
overridable) refuse, leave the tree untouched, record `failed`, and name the ways forward
(`--force-rollback`, or `protected_paths:`/`.gitignore`). `rollback_to` is quarantined.
**Rationale**: This bug class has now recurred twice through two different mechanisms, so
one mechanism is not enough. Refusal leaves work recoverable; deletion does not. Rejected
`git stash -u` as the primary (a stash also captures pre-existing untracked state, and a
failed `pop` on a later task is a worse state than a scoped clean).
**Tags**: `[GITOP]`, `[TESTE]`

## D023 — `dkify implement` gets a real reviewer, built on the agent runtime (2026-09-09)

**Context**: dkify#57 item 4 reported `--allow-self-review` as documented-but-absent.
Review found more: `dkify implement run` never reads the `reviewer:` block of `gates.yaml`
at all (`load_gates` parses only `gates:`), so there is no reviewer on the interactive path
and the config key is inert on every project.
**Decision**: Build the reviewer rather than correct the docs down. It dispatches a
`dk.review` command body through the EXISTING headless agent runtime (`run_headless` +
`result_schema`), NOT through dkd's provider SDK registry. `[FAMLY]` on this path means the
reviewer **agent** must differ from the implementer agent — the agent is the family, since
`.dk/models.yaml` has no family field and each agent is a different vendor's CLI. The
candidate set is the project's own `ai:` list in `.dk/config.yaml`: explicit
`--reviewer <agent>` / `reviewer.agent:` wins (an agent absent from `ai:` is an error, not a
silent fallback), otherwise auto-pick from `ai:` excluding the implementer and preferring one
whose CLI is actually installed (`shutil.which(cli_binary)`, the probe `dkify agents` uses).
Verdict shape is deliberately identical to dkd's `ReviewerVerdict`. Reviewer unavailability is
NOT rejection and must not roll back. `reviewer.enabled` ships `false` (opt-in). Tracked as
dkify#62, split out of #57 so a five-part bug report is not held open behind a feature.
Scheduled last, own PR, `/dk.specify` first.
**Rationale**: Reusing the agent runtime avoids giving dkify a hard dependency on provider
API keys and SDKs — precisely what the distributor exists to contain and what is off by
default. One verdict shape, not two, so the leaderboard and store read both without
branching. Selecting from `ai:` means the reviewer is always an agent the project has already
chosen and configured, and the installed-CLI preference avoids turning every task into a
`reviewer_unavailable` on a project that lists an agent it has not installed (the exact
situation in dkify#57 item 5). `false` by default because shipping it `true` would silently
double every upgraded project's per-task cost. The docs correction still ships in the interim
so no release carries a knowingly false statement.
**Tags**: `[FAMLY]`, `[SPEND]`, `[VERSN]`

## D024 — Stale rendered command bodies fail `dkify check` immediately (2026-09-09)

**Context**: dkify#43 — six commands materially diverged between `.dk/commands/` and
`.claude/skills/` in a live project while `dkify check` reported 91/91. Cause: `check.py:213`
is an existence check (`cmd_path.is_file()`) that never reads the file. `doctor` does compare
content, but a file with no manifest entry classifies as `UNTRACKED` and is reported at
`info` — exactly the pre-manifest projects most likely to be stale.
**Decision**: `dkify check` renders the expected body and compares bytes, reporting
`OK`/`MISSING`/`STALE`, with `STALE` failing the exit code from the first release — no grace
period. The `UNTRACKED` doctor finding is raised to `warn` for agent command surfaces. The
remedy (`dkify upgrade`, not `--adopt`) must appear in the failure text.
**Rationale**: A warning that does not fail is exactly what let six commands diverge
unnoticed. Accepted cost: this breaks CI on upgrade for projects carrying drift, which is
most of them — so the release notes lead with it. Rejected rendering skills as pointers to
the canonical body for now: each agent CLI loads its own file automatically, and a pointer
trades a certainty for a hope (the same argument `CLAUDE.md` makes for the per-agent copies).
**Tags**: `[VERSN]`, `[TESTE]`

## D025 — A gate that cannot run is an environment fault, not a code fault (2026-09-09)

**Context**: `/dk.conductor status` on this repo found `.dk/.venv` absent while the only gate
in `.dk/gates.yaml` resolves through `${DK_VENV:-.dk/.venv}/bin/pytest`. The shell exits 127,
`passed()` scores it red, and `rollback_scoped` discards the task's work — every task,
unconditionally. `gates.EXIT_NOT_FOUND` was added for exactly this distinction (#38) but is
consulted only in `swarm.py:235`, and only to append a message; `implement.py` never consults
it. Separately, `doctor` checks `.dk/.venv` only inside the `installed_packs` loop, so a
`packs: []` project is checked by nothing — while `DK034` already ships the right pattern
(warn + `--bootstrap`) for the distributor's optional venv.
**Decision**: A gate that cannot run never rolls back work. On `EXIT_NOT_FOUND` record a
distinct outcome, leave the tree alone, do not tick. Preflight every gate's tool before the
first dispatch so the spend never happens. Trigger the doctor finding on "do this project's
gates reference `DK_VENV`?", not on whether packs are installed. Offer provisioning rather
than reporting failure — prompting on a first run, and running `doctor` instead when the
ledger shows gates were previously green (a regression, not an unprovisioned project).
Provisioning installs packages: prompt interactively, explicit `--provision` otherwise, never
silent. Tracked as dkify#63.
**Rationale**: Deleting an agent's correct work because a *checker* was missing is the same
class of harm as D021/D022 — it is an SC-001 violation with a different trigger. The ledger
already stores per-run gate results, so first-run and regression are distinguishable without
new state, and they deserve different answers: do not offer to build something that used to
exist. dkify had already reasoned its way to provision-on-demand for the distributor; this
applies it to the venv its own gates depend on.
**Tags**: `[GITOP]`, `[TESTE]`, `[SPEND]`

## D027 — Plugins are integrations, harnesses are tooling; private first, public wired (2026-09-27)

**Context**: Packs mixed two things: integrations with external systems (HubSpot, Gmail,
Plaid, Plane) and domain tooling (finance close, cap table, pitch). Both shipped inside the
wheel, so every project carried all of them and nothing could be private. Proposal v3
(`.dk/plans/plugins-and-app-harnesses.md`) was approved on 2026-09-25; the split was ruled
on 2026-09-27.
**Decision**: A plugin wraps one external system; a harness is tooling for a line of work
and names its plugins. Plane, HubSpot, Google (Gmail and Drive), Slack and Plaid become
plugins; `connectors` splits. `cf`, `cap`, `gtm`, `pitch`, `ops`, `kw` and `ci` become
harnesses in the private marketplace. Everything is private for now; the public source
`data-kinetic/dkify-plugins` exists empty and the public path is built and tested against a
fixture. Visibility belongs to the source, never the entry. Spec 013 is amended by A003.
**Rationale**: Integrations are shared across harnesses and carry credentials; tooling
encodes a job. Separating them lets a harness depend on exactly the systems it uses, and
lets private and customer work live in sources git already access-controls.
**Tags**: `[NOLOG]`

## D028 — Command IDs are `<name>-<verb>` everywhere, owned by registry (2026-09-27)

**Context**: Spec 015 planning found that a dotted command ID (`dataset.onboard`) fails in two
of three agents: Codex's `$` mention stops at the dot, goose's bare-name recipe lookup reads
`.onboard` as a file extension, and the Agent Skills standard forbids dots in a skill `name`.
Planning proposed keeping a dotted ID with a dashed render slug. The owner ruled on 2026-09-27
instead: one dashed ID, no dotted ID anywhere. The same ruling made DK-OS v3 the control plane
in place of Carbon, with its handoff deferred until after spec 016 (spec 015 amendment A002).
**Decision**: A command ID is `<name>-<verb>` in the manifest, the ledger, reports, the context
block, verify, every render path and frontmatter `name`, and it is what the user types. The
grammar is `[a-z][a-z0-9]*(-[a-z0-9]+)*`, and IDs are capped at 64 characters. Ownership is
resolved by one command registry (`command_registry.py`), never by string shape: `dk-*` is core
only, and `<name>-<verb>` is an app command only when `<name>` is a registered `app:<name>`
owner. Owner kinds are open, so spec 016 registers `plugin:<name>` without changing resolution.
No harness, pack or plugin name may be `dk`, start with `dk-`, or equal a core verb, and no ID may
equal a core bare alias, so `plan` keeps meaning `dk-plan`. `normalize_command` keeps its legacy
rewrites for the `dk` namespace only. Dotted pack IDs (`cap.setup`) migrate to dashes through
`dkify upgrade` (D033). Historical ledger rows keep their stored IDs, and queries accept both
forms. App runs stay local under the named refusal `app-command-local-only`. Recorded as spec 015
amendments A001 and A002.
**Rationale**: A dashed ID is the only form every agent can invoke explicitly and the standard
allows, and one ID with one spelling needs no slug function and no ID-versus-invocation table.
A dash cannot distinguish `dataset-onboard` from a bare core alias, or harness `data` +
`set-onboard` from `data-set` + `onboard`, so ownership must come from a registry that refuses
both collisions up front. Rejected: a dotted ID with a dashed slug (the planning proposal: one
command, two names) and shape-based detection (ambiguous by construction).
**Tags**: `[VERSN]`

## D029 — `dkify runs list` is the local listing SC-009 measures (2026-09-27)

**Context**: SC-009 requires that an app run appear in "`dkify runs` listing and filter output".
Today `runs_cli.py` is hosted-only (`submit`, `status`, `cancel`, `sync`). Every local listing
reads `Ledger.index()`, and that call raises as soon as the ledger holds one app run.
**Decision**: Add `dkify runs list [--command ID] [--json]` over `Ledger.index()`. `--command`
matches the resolved ID and its registry aliases, after `command_names.command_id()`, and never
rewrites a stored ID. At the ledger sites that raise today, `canonical_name` is replaced with
`command_id()`.
**Rationale**: This is the smallest surface on which SC-009 can be measured, and it reuses the one
index reader. Rejected: satisfying SC-009 through `auto status` or `conductor` output. That
tests the criterion by proxy and leaves the spec's named surface missing.
**Tags**: `[TESTE]`

## D030 — Tags for 015-app-harness: `[FROZN]` active, `[NOHRN]` defined (2026-09-27)

**Context**: `/dk-plan` 015 reviewed `.dk/tags.yaml` against the spec. `[VERSN]` and `[ZVAL]`
already describe the new schemas, but they are not in `tags.yaml` because they have no runnable
check here. The spec adds two constraints that can be tested: four frozen schema files must stay
byte-identical, and nothing may be written under `harness/`.
**Decision**: Add `[FROZN]` as active, enforced by
`git diff --quiet v3.0.0rc2 -- <4 files>`, which passes today. (Amended 2026-09-27: enforced by `.dk/scripts/check-frozen-schemas.py` against sha256 pins, because CI's shallow checkout has no tags and the `git diff` form failed there.) Add `[NOHRN]` as defined but
inactive, enforced by `pytest tests/test_app_harness_readonly.py`. The 015 task that creates
that test also activates the tag, in the same commit. Leave `[TESTD]` inactive: it runs the full
suite on every `tag check --changed` hook.
**Rationale**: A tag must declare a check that can run (`tags.yaml`). A check on a file that does
not exist yet would fail every `dkify tag check`. CI clones without tags lose the `git diff`
baseline, so `tests/test_frozen_contracts.py` pins sha256 values as a second guard.
**Tags**: `[FROZN]`, `[NOHRN]`

## D031 — App harness validation is a pre-write step; its schemas come from the validator (2026-09-27)

**Context**: FR-020 requires that an invalid harness block `init`, `upgrade` and `upgrade --check`
before any write. The upgrade's first write happens in the `commands` step (the body migration),
and the init's first write happens in `write_config`. `jsonschema` is dev-only (D004).
**Decision**: Add a new step, `app_harnesses`, after `preflight` in upgrade and after
`resolve_packs` in init. It discovers and validates every harness, plans the renders and checks
collisions, then exits 1 with every error it found. A hand-rolled, collect-all validator in
`app_harness/validate.py` owns the constants. `dk.app-harness.v1` and `dk.app-harness-cli.v1` are
built from those constants in `dkify.schemas.EXPORTS` and covered by the drift test, following
the `pack_schema()` precedent. App renders are ordinary `refresh.Artifact`s with owner
`app:<name>`. `reconcile_dropped` gains one keyword parameter, `reconcile_owners`, which accepts
only `app:` owners whose `harness.yaml` is gone.
**Rationale**: Every file dkify writes would go through one decision table, and the only new
exception is the one FR-019 sanctions. Validating inside `core_plan` would come after the
`commands` migration had already written.
**Tags**: `[ZVAL]`, `[VERSN]`

## D032 — goose app renders escape the body's braces and keep `$ARGUMENTS` (2026-09-27)

**Context**: goose recipes are MiniJinja templates. Its `render_command` default path maps
`$ARGUMENTS` to the `arguments` parameter and appends the dk result-reporting block, but leaves
any `{{ }}` or `{% %}` in the body to be evaluated. Its `literal_body` path escapes every brace
but drops argument passing and result reporting. An app SKILL.md is not dkify's text and may
contain template-looking content. (Spec 015 analyze finding A2.)
**Decision**: goose's `render_command` gains `escape_body_braces: bool = False`. When true, the
body's own braces are escaped, then `$ARGUMENTS` is substituted and the reporting block appended
as on the default path. App renders always pass it; core and pack renders never do, so their
bytes are unchanged. App renders use each integration's existing `render_command`, the call
`build_pack_plan` makes, and claude and codex need no change.
**Rationale**: The body reaches the agent byte-exact while app commands still take arguments and
report like core commands. One keyword on one renderer, no new render path. Autonomous decision.
**Tags**: `[TESTE]`

## D033 — Dotted pack command IDs migrate per manifest row, tested on the rc1 fixture (2026-09-27)

**Context**: D028 makes every command ID dashed, but installed packs rendered `cap.setup` and
similar, and `packs/validate.py` required the `<slug>.` prefix. The lesson "an omitted pack plan
is not a removal plan" (2026-09-12) forbids deleting pack renders because a plan left them out.
The rc1 fixture has no pack installed.
**Decision**: Rename every pack command in the wheel to `<slug>-<cmd>` and make the validator
require it. A new upgrade step, `pack_command_ids`, decides per manifest row: a pristine dotted
`pack:<slug>` render is removed with its row and the pack plan writes its dashed render; an edited
one is reported and kept with its row. It runs whatever `--packs` says, and under `--check`
reports and writes nothing. Typed `CommandId` config references are rewritten through the existing
`normalize_command_ids` migration using the registry's pack aliases; tag `applies_to` scopes are
free strings and match through those aliases instead. Ledger rows are never
rewritten. The test overlays a `pack add cap` captured from the `v3.0.0rc2` tag onto the rc1
fixture. `dk.pack.v1` keeps its version, since only a description string changes.
**Rationale**: Per-row, hash-gated removal is the same safety rule every other retirement uses,
and deciding by row rather than by plan keeps the 2026-09-12 lesson intact. Autonomous decision
on the mechanism; the migration itself is the owner's ruling.
**Tags**: `[VERSN]`, `[TESTE]`

## D034 — The lock's content hash carries a length per file (2026-09-27)

**Context**: Clarification Q1 for spec 016 defined the content hash as sha256 over sorted
`(relative path, NUL, raw bytes)`. Planning found that layout ambiguous: files `a`=`X` and
`b`=`Y` serialise to the same bytes as the single file `a`=`Xb\0Y`.
**Decision**: Each file contributes `relpath || 0x00 || u64be(len(bytes)) || bytes`, in sorted
path order. Symlinks and submodules inside an entry are refused.
**Rationale**: A hash that two different trees can share cannot detect a moved tag. The length
field is the smallest change that makes the encoding unambiguous and keeps Q1's properties
(independent of git and of line-ending settings).
**Tags**: `[NOLOG]`

## D035 — `<name>-<verb>` run records are not forced onto frozen `^dk-` wire contracts (2026-09-27)

**Context**: `dk.run.sync.v1`, `dk.run.sync.v2` and `dk.run.v2` constrain `run.command` to `dk`
command IDs, and spec 016 must keep them byte-identical (SC-010). A plugin command record
therefore cannot be projected onto any existing wire contract.
**Decision**: In 3.2, a public-source plugin command record is withheld with the named
refusal `plugin-command-local-only`, a sibling of spec 015's `app-command-local-only`, defined
beside it in `command_registry.py` and applied at the same edges. It is distinct from a
leak-rule refusal.
Core-command records that touch public plugin files are sent as usual. 016 adds no wire
version. The deferred DK-OS handoff lifts this without changing the leak predicate.
Plugin command IDs are dashed (`hubspot-setup`, owner ruling 2026-09-27), and plugin
registration targets DK-OS v3, not Carbon, deferred until after 016.
**Rationale**: Changing a frozen contract is a non-goal. A silent drop or a
`ValueError` inside `project_sync_run` would be worse than a named refusal.
**Tags**: `[NOLOG]`, `[VERSN]`

## D036 — The leak rule covers publication destinations, not processors (2026-09-27)

**Context**: FR-027 says the rule covers "every outbound path". The inventory also found LLM
provider calls (distributor), agent CLIs, `gh issue create` from agent skills, and
`store serve --tailscale`.
**Decision**: The rule applies to run sync, feature sync, task sync, the telemetry sinks, the
worker and ingest result paths, and runs dispatch. The others are listed as N/A in
`016/contracts/leak-rule.md`, each with its reason. A test fails when a new network module is
added without being classified.
**Rationale**: Model providers and agent CLIs process the user's own work in the same way as
the agent that reads the files, and `store serve` answers the user's own tailnet. Refusing them
would break the product without protecting anything the ruling named (telemetry, Carbon,
marketplace builds and exports). Listing them keeps the exclusion visible for owner review.
**Tags**: `[NOLOG]`

## D037 — Manifest schema 2 is written only when a plugin is installed (2026-09-27)

**Context**: Clarification Q2 puts a per-owner rendered-from record in `.dk/manifest.json`.
dkify 3.1 refuses to read a manifest whose schema is newer than its own.
**Decision**: `.dk/manifest.json` gains a `sources` object. The file is written as `schema: 2`
only when `sources` is non-empty, and as `schema: 1` otherwise.
**Rationale**: Projects without plugins stay byte-identical and readable by 3.1. Projects with
plugins are refused by an older dkify, where the alternative is being silently corrupted by
one that drops `sources` and cannot interpret `plugin:` rows.
**Tags**: `[VERSN]`

## D038 — Rendered plugin commands call `dkify plugin exec`, never a cache path (2026-09-27)

**Context**: Plugin runtimes live in a per-user cache keyed by SHA (Clarification Q3). A
rendered command body that named that path would differ per machine.
**Decision**: A plugin command `<name>-<verb>` (dashed, for example `hubspot-setup`) is rendered
with a body that invokes `dkify plugin exec <name> -- <args>`. That command
resolves the pin from the lock, builds the environment on a cold cache and runs the entry
script by subprocess.
**Rationale**: Committed renders stay byte-identical across machines, so `upgrade --check`
stays offline and honest, and one command is responsible for FR-012's error on a fresh clone.
**Tags**: `[NOLOG]`

## D039 — `dk.run.v3` tokens are rebuilt per wire version in `project_sync_run` (2026-10-05)

**Context**: Spec 017 adds `cache_read`/`cache_write` to `TokenUsage`. `project_sync_run` copied
`tokens` whole, so a fifth key would fail every v2 sync and hosted result against
`additionalProperties: false`, and `Ledger.save` swallows the error.
**Decision**: Rebuild `tokens` per version at the projection boundary: v1/v2 carry exactly the
keys among `prompt`, `completion`, `thinking` that the record has; v3 carries all five, `null`
for unknown. The byte-identity test is written first, red.
**Rationale**: One fix covers all seven v1/v2 callers and keeps their bytes identical.
**Tags**: `[FROZN]` `[VERSN]` `[ZVAL]`

## D040 — Headless Claude input is summed over `modelUsage`, with `usage` as the fallback (2026-10-05)

**Context**: `usage` covers only the main-loop model; secondary calls (WebFetch, compaction)
appear only in `modelUsage`, so token counts did not reconcile with `total_cost_usd`.
**Decision**: Sum every `modelUsage` entry when all carry integer counts, applying DKOSPLAT-86's
disjoint thinking rule per model; otherwise fall back to `usage`. Record which in
`result.usage_source`.
**Rationale**: Fix at the source (`[ROOTC]`); a silent mixed source would violate `[LOUD]`.
**Tags**: `[TYPED]` `[LOUD]`

## D041 — Compaction recorders ride a per-run `--settings` file (2026-10-05)

**Context**: Compactions must be captured on every headless Claude run, whatever the target
repo's scaffold state, and must not leak into interactive sessions.
**Decision**: `headless_invoke` always passes `--settings <run>/claude-settings.json` with
stdlib-only `PreCompact`/`SessionStart(compact)` recorders; the reader prefers the session
transcript and falls back to the hook events, and is `null` when it sees neither.
**Rationale**: `CLAUDE_SETTINGS` would be pushed into every scaffolded project by
`scaffold_extras`; the hosted runner reads whatever the repo committed.
**Tags**: `[LOUD]` `[PRIVY]` `[NOLOG]`

## D042 — Context Mode is a user-bootstrapped, local-only, serialized opt-in enforced in `build()` (2026-10-05)

*Superseded for 3.0 by D044 (2026-10-06): not built on `release/3.0`; kept as design input for the 3.6 feature.*

**Context**: `context-mode` 1.0.169 is ELv2, writes `~/.claude` from its postinstall, start script
and hooks, and hard-codes a `/tmp` marker.
**Decision**: Ship only `package.json` + `package-lock.json` as package data; the user runs
`dkify agents context-mode bootstrap` (`npm ci --ignore-scripts`, one native rebuild, probes,
marker) into `~/.dk/runtimes/`. Every hook and the server are rewritten with a per-run
`CLAUDE_CONFIG_DIR` and the proxy neutraliser. `build()` forces it off for dispatched executions
and refuses an explicit request there; runs serialize on `/tmp/dkify-context-mode.lock`.
**Rationale**: Licence (no ELv2 in the MIT wheel, no hosted use without a ruling), isolation of
the developer's setup, and a mechanism rather than documentation for `[ENVSEP]`.
**Tags**: `[ENVSEP]` `[NOSECRET]` `[PRIVY]`

## D043 — No principle tag is activated for spec 017 (2026-10-05)

**Context**: `/dk-plan` reviews Available tags against the stack. Available in `.dk/tags.yaml`:
`NOLEAK`, `TYPED`, `TESTD`, `NOTODO`.
**Decision**: Activate none. `[FROZN]`, `[NOLOG]` and `[NOHRN]` (already active) cover this
feature's tag-checkable constraints; the rest of the brief's tags (`[VERSN]`, `[ZVAL]`, `[LOUD]`,
`[ENVSEP]`, …) are enforced by the named tests in the plan's Testing strategy.
**Rationale**: `TYPED` runs `mypy --strict src/`; mypy is not in `.dk/.venv` and `src/` has never
been checked under `--strict`, so activating it would fail `dkify tag check` for every
contributor. The feature's `[TYPED]` intent (typed fields, `type(x) is int` at the boundary) is
enforced by its parser tests instead. `NOLEAK` waits on spec 016 S6. `TESTD`
and `NOTODO` are unrelated to this feature's risk.
**Tags**: `[FROZN]` `[NOLOG]`

## D044 — Spec 017 is retargeted to the run record; the Context Mode pilot lane moves to dkify 3.6 (2026-10-06)

**Context**: dk-os `main` adopted dkify 3.6 on 2026-10-05/06. Its gates live in `.dk/config.toml`,
which a 3.0 CLI cannot read, and 3.6 (`origin/main` `dee5cb8c`, 3.6.4) has no headless worker, no
`run_sync`, no `dk.run.*` schema, no `tool_calls` reader and no `compare_results`. So no pilot
will run on the 3.0 headless `claude -p` worker. Decided by Philipp; the brief's "Retarget"
section (commit `9bbda300`) is binding.
**Decision**: 017 delivers the `dk.run.v3` record and contract only, in one PR to `release/3.0`:
US-1, US-2 and US-3, plus `dk.run.v3` golden vectors under `fixtures/contracts/dk-run-v3/` (T043)
and the removal of the inert `claude.context_mode` opt-in (T044). US-4 is out of scope (moot on
3.0); US-5 and US-6 move to the 3.6 feature. Their FRs (FR-022–FR-039), SC-4, SC-5 and SC-7 stay
in the spec, marked out of scope in place, and tasks T025–T039 are held (`⛔`) rows the engine
never dispatches. PR-C, PR-D and PR-E do not exist. R0 is `schemas/dk.run.v3.json` and the golden
vectors (this feature) plus `schemas/dk.run.sync.v3.json` (an external dependency: spec 030 S7,
T070/T071). DK-OS pins the `release/3.0` merge commit, never a branch SHA. This supersedes D042
for 3.0: its design is kept as input for the 3.6 feature.
**Rationale**: DK-OS spec 012, rocksteady#77 (R0), the hosted 3.0 runner and the 3.0 CLI depend on
the record, not on the pilot. A config key and a capability that are accepted and ignored are
worse than ones that do not exist, so what T023/T024 landed is removed through a gated task, not
a hand revert. A branch SHA changes when this stacked branch rebases; a merge commit does not.
**Tags**: `[FROZN]` `[VERSN]` `[LOUD]` `[NODUP]`

<!-- Next ID: D045 -->
