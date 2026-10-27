# Decisions

Numbered, dated, never rewritten — supersede an old decision with a new one.

<!-- ## D001 — <title> (YYYY-MM-DD)
**Decision**: …
**Why**: …
**Consequences**: … -->

## D001 — dkify 3.5 carries feature 030's stage-status contract verbatim (2026-09-29)
**Decision**: `schemas/dk.stage-status.v1.json` is copied byte for byte from release/3.0; v2 is generated from `dkify.stage` per 030's contract; evidence uses 3.0's `**Closed by**:` line.
**Why**: the Plane plugin and DK-OS read one contract across 3.0 and 3.5, and `dkify adopt` keeps 3.x specs.
**Consequences**: 3.5 `stage` gains `evidence` and `verify`; a 3.5-native stage shape is ruled out.

## D002 — The plan gate's default is `branch` (2026-09-29)
**Decision**: `guards.plan_gate = "branch"`: off a feature branch, a code edit needs a plan added or changed on this branch. `feature` is the 3.5.0 behaviour.
**Why**: 3.5.0 gates nothing off a feature branch, a wider hole than 3.x's D209.
**Consequences**: every 3.5 project gets the stricter rule at the next install; the PR is held for sign-off.

## D003 — One attribution module owns the rule (2026-09-29)
**Decision**: `dkify/attribution.py` holds the parser (moved from taskrun), the ban list, the finalizer, the range check and the git-hook install; every commit site and the hook call it.
**Why**: 030 FR-006/FR-040: one parser, one finalizer, one ban list.
**Consequences**: `taskrun.parse_attribution` moves; its two callers are updated.

## D004 — The ports fit CORE_LINES = 11000; logic moves out of core where 3.5 designates it (2026-09-29)
**Decision**: Philipp's ruling on B1: no budget raise. DKOSPLAT-61's finalizer is the git hook template `share/hooks/commit-msg.sh` (git runs it on every commit, dkify's own included; CI runs it over the PR's commits and body), not a core module, CLI or `dkify check` leg. DKOSPLAT-77's gh lookup lives in the /dk-stage skill and the v2 schema generator in its test. Proven-dead constants and a triplicated JSON writer are removed from core in the same PRs.
**Why**: CORE_LINES is a gate (plan principle 8); the hook template and skill bodies are where 3.5 puts agent-side and git-side logic.
**Consequences**: supersedes D003 (no `dkify/attribution.py`). What still does not fit is listed per PR with its exact line cost.

## D005 — Stage closure and the stage view leave core; data tables leave code (2026-09-29)
**Decision**: Philipp chose option (d). Core keeps the `**Closed by**` stage field (reported by `dkify --json stage status`) and the branch plan gate. /dk-stage writes the evidence line at close. The plane plugin (dkify-marketplace-private) derives each stage's closure and builds the stage view from `dkify --json stage status`; the dk-os validator (feature 011, `harness prove`) proves an item from main before Done. `dkify stage verify`, `stage evidence` and the dk.stage-status v1/v2 schema files are withdrawn from core. Jev's thresholds and prompts, the environment-fault signatures and ONE merged credential-pattern list move to `share/data/*.json`, read by `paths.data`.
**Why**: CORE_LINES = 11000 is not raised (D004); plugins, skills and data files are where 3.5 puts this.
**Consequences**: supersedes D001 (no stage-status schemas in core). `stage verify --strict` is no longer a core gate: the validator's proof and the plugin's view replace it. The secret-pattern merge makes gate-log redaction and manifest secret checks each catch what the other caught (a deliberate, listed widening).

## D006 — The plane plugin's home is data-kinetic/dk-harnesses (2026-10-10)
**Decision**: The plane plugin lives in data-kinetic/dk-harnesses `plugins/plane` (ported there on 2026-10-07: PR #14, tag `plane--v0.1.0`). dkify's living pointers name that repository: the capability ledger, the README beside the captured stage-status documents, the stage contract test, and feature 001's CLI contract and context. `tests/unit/test_plane_plugin_home.py` holds them there. The leak rule knows both private marketplaces: `data-kinetic/dkify-marketplace-private` stays, and `data-kinetic/dk-harnesses` is added.
**Why**: the plugin was first written in dkify-marketplace-private (#1–#3). Those pull requests are being closed as replaced, so a pointer there leads to code nobody maintains, and to an exit code the plugin no longer uses (link-only is exit 3 in dk-harnesses, not 7). That repository stays private whether or not it is archived, so its name must still never reach a public entry.
**Consequences**: supersedes what D005 says about where the plugin lives; the rest of D005 stands. Feature 001's blocker T006-B001 is resolved. Dated inputs (`_research/`, `briefs/`) keep the old name: they describe the plan as it was.

## D007 — What follows `--` on dkify's command line is the plugin's (2026-10-10)
**Decision**: `cli.main` reads and strips `--json` only before the first literal `--`. `dkify plugin exec <name> -- <args>` starts the entry with `<args>` as written, `--json` included, and a `--json` there does not switch dkify's own output to NDJSON. Before the `--`, or on a line without one, `--json` is dkify's as before.
**Why**: `plugin exec --help` says the arguments after `--` are "passed to the entry", but dkify took `--json` from anywhere on the line. A plugin run as its own skills say (`dkify plugin exec plane -- <verb> --json`) never saw the flag and answered in its human form, so its JSON envelope could not be had through dkify. dk-harnesses' end-to-end test of the plane plugin found it with dkify 3.7.2.
**Consequences**: `plugin exec <name> <verb> --json` written without a `--` is unchanged: dkify takes the flag (`/dk-analyze` writes it so for jev). A consumer sees the fix when its dkify pin moves.

## D008 — The Context Mode lane's tooling lives in `scripts/`; core gets only the seam and the guard change (2026-10-06)
**Decision**: feature 004 adds about 9 core lines (`agent_session_id` on attempts, `gates[].command`, Context Mode's shell tools in `hooks.is_shell`/`edited_paths`). Usage capture, the `dk.run.v3` export, the Context Mode opt-in and the replay harness are repository-only tooling under `scripts/run_usage/` and `scripts/context_mode/`, run from a dkify checkout (brief AD-1).
**Why**: `CORE_LINES = 12000` has 144 lines free; the reader with its shell-read parser is an estimated 450–600 lines; D004 refused a raise.
**Consequences**: a developer without a dkify checkout has no capture until it moves into core, scheduled for when dkify#546 frees the budget (the issue is filed with Stage 2).

## D009 — dkify projects to `dk.run.v3`; dkify-ops transports (2026-10-06)
**Decision**: `scripts/run_usage export` is the one projection of a 3.6 attempt to `dk.run.v3`. It writes NDJSON to stdout (or `--out`), leaves `workspace_id`/`repository_id` null, and marks replay records by location and binding (`.dk/specs/004-context-mode-36/contracts/run-usage-export.md`, agreed with dk-os spec 014 S5). dkify builds no transport.
**Why**: brief AD-8/AD-9; the attempt's semantics are dkify's, and dkify-ops imports nothing from dkify.
**Consequences**: if dk-os later projects inside dkify-ops, the golden vectors are the contract and `project.py` is deleted in that change.

## D010 — `dk.run.v3.json` is vendored from `058858bb` until 017's release/3.0 merge commit exists (2026-10-06)
**Decision**: byte-for-byte copy of the 017 branch's file at `058858bb` (sha256 `27421396…383467d`), the same bytes dkify-ops vendored; a digest test holds it. Both sides re-pin to the merge commit when X-A lands.
**Why**: nothing is on `release/3.0` yet; waiting would block Stage 2 entirely.
**Consequences**: the CI comparison against the merge commit is a held task until X-A.

## D011 — Philipp's decisions on the Context Mode pilot: R1 = A, R2 = C, R3 = B (2026-10-06)
**Decision**: R1 = A, a per-session server marker directory with no package change (fallback B, reported, never silent). R2 = C, a per-session launcher now and a project-wide surface only on a "dkify default" verdict. R3 = B, the Elastic-2.0 ruling is sought now, in parallel; internal pilot use proceeds.
**Why**: Philipp's ruling, 2026-10-06 (recorded in the brief by commit `17bdea4a`).
**Consequences**: no core lines for delivery; the four licence questions are an owner ask in the PR; the package never enters the repo or the wheel (a test).

## D012 — Feature 004 ships as one PR; its stages are commit ranges (2026-10-06)
**Decision**: one PR to `main` for the four stages; `stage-status.md` keeps the stage boundaries, and no stage closes before the PR merges.
**Why**: the operator's instruction for this run; it supersedes the brief's one-PR-per-stage Delivery line for this feature only.
**Consequences**: reviewers review by stage commit range; every stage close happens after the merge, by a person.

## D013 — The replay harness's load budget is `dkify.budget.size(cfg)` (2026-10-06)
**Decision**: the harness imports `dkify.budget` (dkify#607, DKOSPLAT-101 on main) and waits while the 1-minute load exceeds `budget.size(cfg)`; without the module it refuses to run.
**Why**: one machine-wide budget (`[NODUP]`); no load number of the harness's own.
**Consequences**: the replay cannot run until #607 merges; this PR does not stack on it.

## D014 — `dk.run.v3.json` is main's own file; D010's re-pin is moot (2026-10-09)
**Decision**: the branch's vendored copy and its digest test (`tests/unit/test_run_v3_vendored.py`) go; the schema is `main`'s `schemas/dk.run.v3.json` from #617, pinned by `tests/unit/test_run_v3_contract.py`, the same 27421396… bytes. T030 is done by that, and T031 proves the export against #617's golden vectors.
**Why**: X-A, the `release/3.0` merge commit D010 waited for, will never exist: 3.x is frozen (2026-10-05) and Philipp decided on 2026-10-06 that R0 lives on `main` (#617, merged 2026-10-07). Merging `origin/main` into this branch (port to 3.7.2) brought the file in with identical bytes.
**Consequences**: supersedes D010. dkify-ops (dk-os #108) keeps its vendored copy; the bytes are equal, so it does not re-pin.

## D-20261016-image-outside-core — The release image is built outside core (2026-10-16)
**Decision**: Feature 675's image lives in `image/` (Dockerfile, dockerignore, build constraints, builder pins, consumer and operator guide), `scripts/release_image.py` (the one build entry point for CI and for a person rebuilding a tag), `schemas/dk.release-image.v1.json` and the workflows `image.yml` and `release-image.yml`; `tag-version.yml` only dispatches. No line of `src/dkify` changes.
**Why**: CORE_LINES = 13,500 has 101 lines free on 2026-10-16 and feature 674 needs up to 95 of them (D004's ruling: no raise); building and publishing an image is release tooling, not dkify's runtime, and the script must run on a runner that has not installed dkify.
**Consequences**: the image's behaviour is proven by `tests/unit/test_image_*.py`, `test_release_image_*.py` and the PR job, not by core tests. D015–D016 are feature 674's (`674-memory-hygiene`).

## D-20261016-image-reproducible — The release image is bit-for-bit reproducible, checked before it is published (2026-10-16)
**Decision**: every build input is pinned in the tag's tree (frontend, base, uv, BuildKit and binfmt by digest; Debian packages by snapshot date; build backend and runtime dependencies by hash); timestamps come from the commit (`SOURCE_DATE_EPOCH`, `rewrite-timestamp=true`); dkify is installed by the base image's pip into the system site-packages. A release builds the tag twice without cache and publishes only an equal digest; every PR does the same for linux/amd64.
**Why**: the brief's "reproducible from the tag" is checkable only as a digest comparison. A spike on `f6212585` got `sha256:f6ced4f2…` from two cacheless builds once uv's timestamped `uv_cache.json` and the venv's timestamp-mode `.pyc` were removed (`.dk/specs/675-release-image/research.md` R1).
**Consequences**: no BuildKit SBOM or provenance in the index (they carry run data); attestations go through `actions/attest` as registry referrers. Moving any pin is a commit, and a build that is not reproducible is red on the PR.

## D-20261016-image-starts-from-tag — A release image starts from the tag, by dispatch, and its tags never move (2026-10-16)
**Decision**: `tag-version.yml` runs `gh workflow run release-image.yml --ref vX.Y.Z` after it pushes a new tag; `release-image.yml` also runs on a pushed `v*` tag. The image is pushed by digest, then tagged `vX.Y.Z` and the full commit, never `latest`; a tag that already points elsewhere is refused. The digest goes to a notes-only GitHub Release (`image.json`, never a wheel), the run summary and a run artifact — the GitHub Release subject to the release owner's sign-off, since AGENTS.md records "no GitHub releases" (owner, 2026-10-05).
**Why**: a `GITHUB_TOKEN` tag push starts no workflow except a dispatch; running on the tag ref makes the provenance name `refs/tags/vX.Y.Z`. DK-OS's B3 probe and the 3.x image's DA-15 rule accept only immutable references. PR #565's owner decision freezes wheels; DKOSPLAT-43 (same owner, later) asks for release notes.
**Consequences**: a release is retried with `gh workflow run release-image.yml --ref vX.Y.Z`; if the owner refuses the GitHub Release, the `github-release` step goes and the rest stands.

## D015 — The memory-hygiene rule is a tag: general check kinds in core, `MEMHY` as packaged data (2026-10-16)
**Decision**: feature 674 adds the tag check kinds `max_lines`, `unique` and `paths_exist`, a per-rule `scope`, and `dkify tag check --root DIR` to `tags.py`, and ships the `MEMHY` definition in `share/data/tags.toml` (packaged copy only), which `dkify tag add MEMHY` copies into a project's config. There is no `dkify memory check` command and no `[memory]` config table; the budgets are the tag's own `max_lines` values.
**Why**: `CORE_LINES = 13500` had 101 lines free at `f6212585`. A dedicated command measured +94 at its most compressed, before its edge cases; the tag-system spike measured +61 and brings the edit hook, `dkify check`, annotations and `dk:allow` with it. No raise was asked (D004, D008).
**Consequences**: the ledger row `memory-hygiene` turns green with this feature. A stale-blocker check (an Active blocker whose tasks are all done) and git-dated freshness stay out: a per-file rule cannot see task state. If Philipp prefers the command, it needs a ruling of about +110 lines and supersedes this decision.

## D016 — A resolved blocker moves verbatim to `memory/archive/blockers-resolved.md` (2026-10-16)
**Decision**: a feature's `memory/blockers.md` holds live entries only. When a blocker is resolved, its entry (with the `**Status**: Resolved <date> — <evidence>` line) moves verbatim to the same feature's `memory/archive/blockers-resolved.md`, and `blockers.md` keeps one pointer line to the archive. The move happens in the lead session after a wave merges, never inside a swarm lane.
**Why**: `MEMHY` fails a resolved entry left in the live file; `/dk-implement` said "never delete a blocker; mark it Resolved", which contradicts it (dk-os X-2). dk-os 010 T030 already used this convention and proved it loses no line.
**Consequences**: `/dk-implement` and `/dk-swarm` say so; dkify's own `001-dkv3-port` archives its two resolved blockers in this feature. Moving an entry is not an append, so a lane doing it conflicts with a lane appending a blocker, exactly as marking it Resolved in place did.

## D-20261018-core-budget-15000 — CORE_LINES is 15,000 for 3.9; 4.0 brings it down (2026-10-18)
Owner ruling: the core line budget (`tests/acceptance/test_budgets.py`) is 15,000 for 3.9.0 (feature 005), superseding the same day's 15,750; reducing it to an efficient target (proposed ≤ 12,000) is the 4.0.0 milestone goal, data-kinetic/dkify#740. Over budget means trim, not raise.

## D-20261020-core-budget-15350 — CORE_LINES is 15,350 for C8, `dkify app check` (2026-10-20)
Owner ruling: 15,350 so C8 (#792) lives in core — the dkav3.app.v1 keyword-subset validator and `dkify app check` run in every app's CI with no extra install. Core was at 15,099 with no dead code to cut. The 4.0.0 reduction (#740) stands and absorbs it.

## D-20261019-core-budget-15100 — CORE_LINES is 15,100 for dk-os's #760–#765 (2026-10-19)
Owner ruling: 15,100 for 3.9.0, for the fixes dk-os is blocked on (#760 check's sync leg on committed renders, #761/#762/#764 doctor, #763/#765 Codex) and the Codex lane pins; no dead code was left to cut. The 4.0.0 reduction (#740) stands.

## D-20261018-674-squash — 674-memory-hygiene lands as one squashed task commit (2026-10-18)
`dkify task verify` commits with a pathspec, which git refuses during a merge, so 005's T001 squash-merged `origin/674-memory-hygiene` (421f731) as one verified commit (c290ae8a). PR #712 is superseded by 005's Stage 1 PR.

## D-20261018-plugin-delta-env — plugin gates get the task delta as DK_CHANGED_FILES (2026-10-18)
`task verify` writes the task's delta against `snapshot.json` to `.dk/runs/<run_id>/changed-files.json` and passes its path as `DK_CHANGED_FILES` to `[gates] plugins` (005 T007, #714/#728). Not a `dk.plugin-gate.v1` request key: jev's request model forbids extra keys, so a new key would turn every jev-gated task red. jev must read the file to judge only the task's changes (dk-harnesses owner).

## D-20261018-cold-cache-fail-closed — a cold cache hydrates lock pins or fails closed (2026-10-18)
`dkify sync`, `plugin exec`, `eject` and harness check fetch a lock-pinned entry the cache lacks at exactly its ref and sha (a `dir:` source: rebuilt from the folder) and accept it only at the lock's content hash; otherwise they fail closed naming it (005 T018, T022, #725). The old carry-forward from `.sync.json` is gone, so a CI job with an empty DKIFY_HOME needs access to the marketplace.

## D-20261018-dkify-ops-pull — dkify-ops pulls from dkify; dkify never writes under ops/ (2026-10-18)
Agreed with dk-os 018 (Track B) on dkify#738: dkify-ops, in its detached session-end, runs `dkify --json usage export [--since]`, `dkify --json usage digest` (opted-in only) and `dkify --json feedback incidents`; their output is frozen in `schemas/contracts/dkify-ops-pull.md` with replayed vectors. dkify reads `benchmarks.json`, `advisories.json`, `community.json` (and later `constitution.json`, `heal-recipes.json`) from `<connection root>/.dk/runs/ops/` when present and degrades without them. dkify authors the digest, `dk.incident.v1`, `dk.heal.patch.v1`; dk-os authors `dk.benchmarks.v1`, `dk.community.registration.v1` and the advisory shape.

## D-20261019-benchmarks-cohorts — dkify reads DK-OS's `dk.benchmarks.v1` `cohorts[]`; DK-OS does not change (2026-10-19)
The Status UI had been built against the intent-sync brief's example `{cohort, baseline: {lanes}}`. Track B froze `dk.benchmarks.v1` as `cohorts[]` with a contributors `threshold`. The owner chose: dkify adapts (T025). No released dkify read either shape, since the reader arrived unmerged in 005. `report.py` matches on (stack, lane), takes the most-contributed cohort per lane, and gives null, never 0, when none matches. Adding `lane` and `stack` to `dk.run.v3` is post-launch (#747).

## D-20261019-advisories-keyed — dkify reads `advisories.json` as DK-OS's seam defines it (2026-10-19)
`dk.incident.advisories.v1.advisories` is an object keyed by fingerprint, each value a `dk.incident.advisory.v1` `{fingerprint, status: open|fixed|wontfix, fixed_in, hint, advised_at}`. `fixed_in` is the first dkify **release** that has the fix, not the commit sha that `dk.incident.v1.fixed_in` carries. `dkify doctor` warns about an open local incident only when its advisory is `fixed` in a release newer than the installed dkify (T026). dkify moved because its reader was unmerged, while DK-OS's is a published contract (D165).

## D-20261020-ground-cite-default-branch — planning cites a grounding fact at the merge-base when its paths are unchanged on the branch; no digest pin (2026-10-20)
**Decision**: feature 741 (#710). `/dk-specify` and `/dk-plan` cite a fact they write to `.dk/ground/<area>.md` at the commit they read its sources at:
- when `git diff --quiet "$(git merge-base HEAD origin/<default>)" HEAD -- <paths>` succeeds, they cite that merge-base;
- otherwise they cite HEAD.

The note template (`share/templates/ground.md`) states the rule. There is no `dkify ground pin`, and `src/dkify/ground.py` is unchanged.
**Why**:
- The merge-base is on the default branch, so it survives a squash merge as well as a merge commit, and v3.9's rule (`git diff <sha> HEAD`, `ground.py:42-46`) keeps judging the fact.
- dkify's own `main` now merges with merge commits (36690320 and the four merges before it have two parents).
- A content digest per source line would cost about 30 core lines, and the budget has 25 free for the whole 739–743 stack (D-20261018-core-budget-15000: trim, not raise).
**Consequences**:
- A fact citing a commit made only on a squash-merged branch, typically a `probe:` fixture the branch added, turns unverifiable after the merge. The next planning run that relies on it re-checks and re-cites it, as for any unverifiable fact.
- If an owner wants that case closed mechanically, pin is the follow-up, and it needs budget.

## D-20261020-no-ground-check-leg — dkify check gets no grounding leg (2026-10-20)
**Decision**: feature 741 (#710). `dkify check` gets no leg for grounding notes, neither failing nor warning. `dkify ground status` is the report; `/dk-specify` and `/dk-plan` re-verify a stale or unverifiable fact when they rely on it. v3.9 has no such leg either: its only leg in this area is the product model's (`check.py:147-151`).
**Why**:
- Grounding notes are a cache, so a stale fact is a miss to re-check on use, not a defect.
- A failing leg would make every change to cited code also a notes change. That is a maintenance tax #710 does not ask for, and it would push people to cite less.
- A warning-only leg would always pass and add noise to every CI run.
- #711's product model is different: its nodes must stay current, and v3.9 checks them (`ground.findings`, `ground.py:88-110`).
**Consequences**: CI does not see stale notes. If an owner wants a CI signal later, it is a few lines in `check.py` calling `ground.facts`. It goes to Nick in the PR as "Needs your decision".

## D-20261020-ground-cost-measurement — a planning run's grounding cost is measured by repository-only `scripts/ground_cost.py` on core `dkify.usage` (2026-10-20)
**Decision**: feature 741 (#710). `scripts/ground_cost.py --session <id> --feature <name>`, run from the measured project's root, reads that Claude Code session's transcripts through `dkify.usage` (`session_files`, `read_lines`, `usage`, and the private `_tool_uses` and `_shell_commands`). The window runs from the session's first prompt to the first write of `.dk/specs/<feature>/spec.md`, through `Write`, `Edit`, `MultiEdit` or a shell write named by `hooks.shell_targets`, subagents included. The script appends one `ground.usage` record (`dk.ground-usage.v1`) to the project's `.dk/runs/events.jsonl` through `emit.event`, or the reason it cannot: `transcript-missing`, `prompt-not-found`, `spec-write-not-found` or `window-empty`. `feature.new` is unchanged.
**Why**:
- #710 asks that "the run log can record the tokens spent before the spec's first write".
- Core `dkify usage` measures task attempts only (`usage.py:592-605`), and a core subcommand for planning runs would cost about 35 lines the budget does not have.
- The runs that prove the saving are headless sessions started by a person, and `claude -p --output-format json` prints their session id. Nothing else needs `feature new` to record it.
**Consequences**:
- Only Claude Code runs are measured.
- The measurement runs from a dkify checkout.
- The script depends on two private helpers of `dkify.usage`, named in one place and pinned by its fixture tests.
- The comparison of three live runs (741 T014) is started by a person, because it spends real tokens.
## D-20261020-rename-lists-matches — feature rename keeps v3.9's rewrite rule and lists every match it leaves (2026-10-20)
**Decision**: feature 739 (#705), on top of v3.9's `feature rename` (7446f0e5).
- **The rewrite rule stays v3.9's.** The move is staged, and only the folder's own Markdown is rewritten (`features.py:186-198`). Two additions:
  - the `**Feature**:` value is also matched in the templates' backticked form;
  - a first line that starts with `#` and holds the old name is rewritten.
- **Everything else is listed.** Every other line holding the old name or `feature <NNN>` (any case), in tracked or untracked, non-ignored files, is printed as `path:line: text`. It is grouped by path as `fixtures`, `tests`, `docs` or `code` (739 research R4), and the same appears in `--json` as `matches`.
- **The rename prints three commands**: the commit of the staged move, then `git switch -c <new>` and `git push -u origin <new>`. The branch is never touched.
- A digits-only `<new>` keeps the slug. A changed number that `taken_numbers` holds is refused, exit 1, naming the next free one.

**Why**:
- v3.9 never rewrites a fixture, a quoted string or a record outside the folder, because it rewrites nothing there. The issue's second Done-when bullet asks for the list, not for more rewrites.
- dkify's own templates write ``**Feature**: `NNN-name` ``, which v3.9's rule misses (739 research R11).
- A verify before the staged move is committed splits it across two commits (739 research R11, spike 2). The printed commit guards against that at no cost.
- Supersedes this branch's D-2026-10-20-rename-rewrites-structural-refs, which was never on main.

**Consequences**:
- A path into the old folder from outside it is listed, not rewritten, so the person fixes it.
- `git grep -F` also lists a longer name that starts with the old one.
- Whether `rename` should commit by itself is left to Nick (739 plan § For Nick).
- About +18 core lines (739 T016, T018, T019).

## D-20261020-rename-carries-latest-attempts — feature rename carries each task's latest attempt to the new name, append-only (2026-10-20)
**Decision**: feature 739 (#705).
- **The carry.** After the move, for each task whose latest attempt is under `<old>` and that has no attempt under `<new>`, the latest line is appended once more through `runlog.record_attempt`. It gets `feature` = `<new>` and `renamed_from` = `<old>`, which is an added field of `dk.task-attempt.v1`. Every existing line stays byte for byte.
- **The attempt number.** `taskrun._record` numbers the next attempt from the highest `attempt` recorded for the task under the feature.
- **Not an attempt.** `report.attempt_lines` skips a line with `renamed_from`, so `report` and `usage` never count it.
- **The active feature.** It follows the rename when it was `<old>`, or when the current branch is `<old>`.
- **Already moved.** With no `.dk/specs/<old>/` and an existing `.dk/specs/<new>/`, the same command only carries this checkout's records. That serves a second checkout, and a run interrupted after the move.

**Why**: on v3.9 a rename turns a `blocked` task and an `awaiting_merge` task `runnable`, and `task begin` starts both again. The attempt count restarts, and the old branch names no feature (739 research R11, spike 1). `state.fold` reads each task's latest line (`state.py:134-199`), so one appended line per task restores the state.
- Appending keeps v3.9's rule that `tasks.jsonl` is append-only history (`features.py:151-153`).
- It cannot lose a line written at the same moment.
- Supersedes this branch's D-2026-10-20-rename-carries-records (rewrite in place), which was never on main.

**Consequences**:
- `tasks.jsonl` grows by one line per task of a renamed feature.
- `nudge` sees a carried failure as the task's latest failure, which is true.
- An older dkify's `report` counts a carried line as one more attempt.
- Each other checkout runs the command once after taking the rename commit.
- Plugins keep their own records under the old name.
- Full-gates records are keyed by head and need nothing; v3.9 refuses while a swarm run of the feature is open.
- About +11 core lines (739 T017).
## D-20261020-model-builds-on-v39 — 742-product-model finishes #711 on v3.9's model, in `ground.py` (2026-10-20)
**Decision**: 742-product-model adds three changes to v3.9's `src/dkify/ground.py` (005 T015, `4d7415b4`) and no new module. `dkify model show` names the spec folder that each node's last commit touched (`--name-only --full-diff` on the `git log` it already runs). A `**Tests**:` entry that names no existing file or test is a finding of the `model` leg. The overlap scan compares the specs of the active feature and of every feature whose spec folder the change touches, and a citation needs a slash, so `[model:mid]` is not one. Cost: +6 non-blank core lines, measured on a prototype that passes v3.9's model tests. The first plan's seven decisions (area files, render in a marker, invariant prefixes, the spec-trees helper, open-spec overlaps, `check.model` levels, the body) were written for a 07e8476b base without a model. All but the body are superseded, and none was merged.
**Why**: v3.9 already has the node files, the drift rule, the overlap scan and the commands (`ground.py:68-161`, `check.py:146-158`). What it lacks against #711's Done-when is the spec in `show`, a check on `**Tests**:`, and an overlap report from CI's detached checkout. The core budget has 25 free lines for the whole 739–743 stack and #792 (D-20261019-core-budget-15100: trim, not raise).
**Consequences**: a model whose `**Tests**:` names a test that does not exist starts failing the `model` leg after the upgrade; UPGRADING says so. Cut for the budget and listed in 742's spec: rules on the spec itself (FR-008), branches not named like a feature, unfetched origin branches, dropping finished features (FR-010), and `check.model` levels (FR-011).

## D-20261020-model-generated-by-project — lines generated from configuration come from the project's renderer, checked by a `command` tag (2026-10-20)
**Decision**: a model node that holds lines generated from configuration (#711's first step) gets them from the project's own renderer. The renderer rewrites the lines between its own markers, and its `--check` mode exits 1 when they differ. The node's `**Cites**:` names the configuration and the renderer. A `command` tag in `.dk/config.toml` runs the check in `dkify check`. dkify runs no render command and parses no generated section. `/dk-model` teaches the pattern, and 742's reduced fixture is the worked example.
**Why**: the tag mechanism exists, runs in `dkify check` and fails closed (`tags.py:1-25`). With v3.9's drift rule, it reports both a hand edit (the tag) and a configuration change never rendered (the node's cited config changed without it). Making dkify render (`<!-- dk:render <command> -->` with a digest in the end marker) measured +24 lines on a prototype, about 17 trimmed, against 25 free for five features.
**Consequences**: each project writes its renderer's check mode once per kind of configuration. `dkify model render` still regenerates only `INDEX.md`. If the stack's budget is raised or freed, the dkify-render route is the alternative on file (742 research R3).

## D-20261020-dk-model-command-body — seeding and updating the model are `/dk-model`, a command body (2026-10-20)
**Decision**: `share/commands/dk-model.md` carries `/dk-model init` and `/dk-model update <area>/<name>…`. They are not core commands. `init` runs `dkify model init` when `.dk/model/` is missing. It reads `dkify --json ground status`, re-checks stale or unverifiable facts against the code, drafts one node per user-visible behaviour with `**Cites**:` and `**Tests**:`, runs `dkify model render` and `dkify --json check`, commits nothing, and ends with a review list. `update` reads the node against the committed code, edits it, renders and commits it. The body also teaches the generated-lines pattern (D-20261020-model-generated-by-project).
**Why**: dkify's rule is that the agent does the work and dkify reports and verifies. v3.9's `dkify model init` writes a skeleton. Seeding needs judgement about what a user-visible behaviour is, and a core command that starts an agent with write tools would be new ground for core.
**Consequences**: the body is linted like the others (≤ 9 KiB, its `dkify` calls in the lint's CLI map). `dk-model` joins `validate.CORE_COMMANDS` on an existing line. The AGENTS block gains one line and stays under its 8 KiB budget. `AGENTS.md` is re-rendered with the guarded two-line sync. Codex allows `dkify model show` without a prompt, and not `init` or `render`.

## D-20261021-release-image-artifact-only — Keep the GitHub Release freeze
Owner answer on 2026-10-21 to #748/spec675 Q1: “Keep the rule: artifact-only fallback (Recommended)”. Release-image records and notes go to the workflow summary and the 90-day artifact, without a GitHub Release or wheel release asset. Remove the release-creation CLI/step and contents-write grant; preserve digest publication, reproducibility, smoke and attestations. This authorizes the fallback implementation under the existing merge instruction, not cutting a release, changing hosts, raising budgets or updating consumer pins.

## D-20261021-maintainer-principles-split — keep tool-maintainer rules local (2026-10-21)
**Decision**: Keep the selected shared constitution as the common baseline and put dkify-specific maintainer principles in this repo's .dk/memory/principles.md. Keep the shared memory seed generic; do not add a repo constitution override or new tags/gates for this documentation change.
**Why**: Nick requested a lightweight scaffold usable broadly while preserving the constraints needed to maintain the tool. Constitution selection replaces whole documents; init seeds memory from shared sources, so a separate maintainer guide avoids exporting dkify's internal process to consumer apps.
**Consequences**: AGENTS.md and existing owner decisions remain the detailed convention/limit sources. Runtime behavior, consumer templates and machine policy are unchanged. Consumer-neutral defaults and integration boundaries remain review responsibilities backed by existing tests, with enforcement status stated explicitly.

## D-20261021-numbered-intents — standalone briefs are intents; plans belong to specs

**Decision**: Nick requested `.dk/intents/NNN-descriptive-slug.md` for standalone briefs, with date, version and other metadata inside each document. Feature implementation plans remain `.dk/specs/<feature>/plan.md`. The shared intent template and authoring guidance adopt this convention; this repo's 16 old standalone notes migrate with unchanged bodies and recorded legacy paths.
**Compatibility**: Branch guards and task ownership recognize intents while retaining legacy `.dk/plans/` input for existing consumers. Number allocation/collision review and metadata are agent authoring conventions, not a new CLI, lock or runtime schema validator. The runtime guard checks canonical names and branch provenance.
**Scope**: The readiness intent describes scrubbing and reorganizing this repository. It does not approve branch/history deletion, runner changes, a release or public visibility. Machine constitution and untracked root drafts remain untouched.

## D-20261021-working-artifacts — keep development inputs out of current public source

**Owner instruction**: Nick authorized deleting root `briefs/` in PR #821 and requested excluding `_research/`, agent folders and Archify working artifacts. Remove the tracked briefs/research and generated `.codex/hooks.json`; ignore repo-local agent/editor/diagram output. Keep useful maintainer guidance in docs and preserve packaged agent templates, renderers and synthetic fixtures as product inputs.
**Boundaries**: Keep local ignored outputs available and regenerate hooks with sync; do not delete user drafts. Historical inputs remain in Git at e8fa348e79eab9cd6c6adf31071e58a026b08289. This approves current-tree removal, not history rewriting, branch retirement, public visibility, releases or runner changes. Intent 017 records the remaining review.

## D-20261021-upgrade-source — proposed upstream identity for guided upgrade (2026-10-21)

**Status: PROPOSED, not an owner ruling.** Feature 821 is research/planning only, awaiting approval.
**Proposal**: Default discovery to trusted dkify main under the existing distribution policy; resolve once to an immutable commit, compare version and SHA, and preserve source provenance. Never use a consumer app's origin as the tool upstream. Explicit tags/commits remain selectable after review.
**Reason**: Installer updates already follow main and version-only comparisons miss same-version changes. See `.dk/specs/821-guided-upgrade/research.md` and `plan.md`. No publication policy change is proposed.

## D-20261021-upgrade-boundary — proposed deterministic migrations and two skills (2026-10-21)

**Status: PROPOSED, not an owner ruling.**
**Proposal**: Keep known ownership-proven migrations, layered settings, previews and recovery in the CLI. Offer `$dk-upgrade` in the current agent session for alignment decisions and a separate `$dk-memory-audit` for evidence-linked recommendations. Preserve user policy/overrides; source-memory edits require separate approval. No nested agent execution, blanket force scrub or automatic provider/model changes.
**Reason**: Deterministic file migration and policy judgment need different evidence and authority. Both proposed skills are currently unimplemented; see feature 821's migration/skill contract.

## D-20261021-upgrade-approval-gates — proposed size and recovery gates (2026-10-21)

**Status: PROPOSED, not an owner ruling.**
**Proposal**: Approve feasibility/preview first: measure an exact core allocation and prove interrupted/offline installation recovery in isolated tool directories. Require explicit owner allocation approval before production additions and proven recovery before activation support. Shared-runtime impact must be reviewed even for projects excluded from file migration.
**Reason**: Current core is 15,350 lines against a 15,350 limit. Existing uv installation and sync are not a durable fleet transaction. This proposal authorizes no budget/dependency increase, real upgrade, PR/merge or later milestone implementation.

## D-20261021-upgrade-build-authorized — execute the approved design under existing limits (2026-10-21)

**Owner instruction**: Nick: “this looks good, proceed to dk-auto, stage, build this”. This approves the guided-upgrade design and execution workflow, superseding the research-only restriction in feature 821's initial proposals.
**Boundaries**: The existing 15,350-line core cap, dependency policy, no-push build setting and consent for actual installation/fleet changes remain. Stage 1 measures size and proves isolated recovery; T004 records an exact allocation/reclaim decision before production additions. Stage closure uses the configured ask policy unless Nick explicitly allows local closure. Preserve untracked root drafts.

## D-20261021-upgrade-allocation-approved — 17,350 core cap and local stage closure

**Owner instruction**: Nick answered “1 - yes, 2 auth increase” to the explicit choices of local stage closure and a 17,350-line cap for feature 821 (+2,000 maximum). This supersedes the allocation/closure restrictions in D-20261021-upgrade-build-authorized; it grants no further numeric increase.
**Decision**: Set CORE_LINES to 17,350. Build may close stages locally after green configured gates and dkify check, recording local verification without claiming PR merge. Dependency, startup and consumer-contract constraints remain. No push, PR, merge, provider installation, real CLI replacement or real registered-project migration is granted by this approval.
**Support evidence**: Stage 1 has 3,466 integration tests, 46 timing tests, check green and three independent approvals. The synthetic recovery experiment supports designing the uv helper; actual dkify/PyYAML recovery and interrupted replacement remain T011 proof gates. Unsupported or unverifiable installations stay preview/manual.

## D-20261021-upgrade-allocation-extension — 18,350 core cap

**Owner instruction**: Nick replied “continue with $dk-build to complete the work” directly after the request to approve the concrete 18,350 cap (+1,000 beyond the previously approved 17,350). This approves that exact proposal, recorded in feature 821 verification/allocation-extension.md.
**Decision**: Set CORE_LINES to 18,350. T011 measured 17,219 lines, leaving 1,131 under this cap for the remaining implementation. The remaining 525–955 estimate is provisional; the enforced cap still decides.
**Boundaries**: No further numeric increase, dependency exception, startup-budget change, actual CLI/fleet mutation, provider installation, version bump, PR, push or remote merge is authorized. Existing local stage closure remains approved. T011's actual recovery proof applies only to its explicitly measured support matrix; unsupported variants stay manual.

## D-20261022-open-source-license — Apache-2.0 and scoped MIT-0

**Owner instruction**: Nick approved the licensing proposal, requested implementation, commit and PR to main, and supplied **Data Kinetic Corp** as the copyright-holder name. He separately confirmed "Yes, Data Kinetic Corp owns them and authorizes Apache-2.0" for the vendored dkav3 schema and conformance corpus on 2026-10-22.
**Decision**: Apache-2.0 for dkify-owned implementation/documentation and the authorized dkav3 imports; MIT-0 for the exact reviewed scaffold files enumerated in REUSE.toml. The combined distribution expression is Apache-2.0 AND MIT-0, not a license choice for the entire project. Preserve source pins, contract bytes, existing third-party notices and valid previous grants. The repository-owned Context Mode wrapper becomes Apache-2.0; its separately installed Elastic-2.0 dependency retains its terms.
**Boundaries**: No version bump, release, merge, repository visibility switch or waiver of third-party/contributor rights and confidentiality review. Intent 017 and docs/licensing-review.md retain the remaining publication work. File licensing and commit attribution are separate; the attribution identity is not a contributor's rights certification.

## D-20261022-public-readiness-plan — preparation before owner-gated exposure

**Status: PROPOSED implementation design, not an owner publication/security ruling.** Nick requested dk-auto from intent 017 v1.2.0 after conditionally merging #806 if green/nonconflicting. #806 remains draft/conflicting with T017 held, so no merge was eligible or performed.
**Proposal**: Preserve/inventory privately, prove recovery, obtain scoped decisions, bound source/distribution content and keep existing canonical stamps, review history/hosted surfaces and rights, then prepare isolation and a separately approved frozen-scope cutover. Use repo-only stdlib tooling, existing licensing answers and no new runtime dependency/budget. Optional container relocation and pinned audit-tool acquisition remain owner-gated proposals.
**Authority**: This planning request authorizes neither cleanup/retirement, settings/runner/host changes, history or consumer-pin migration, legal waivers, scanner installation, release/package exposure nor public conversion. Actual approvals bind exact scope and cannot be inferred from a skill, a passing gate, an agent's receipt or elapsed time. No task/evidence commit occurs between final owner authorization and the visibility action; sanitized evidence follows the transaction.

## D-20261022-public-readiness-local-stage1 — local close and preparation PR

**Owner instruction**: Nick requested "$dk-build end to end this spec thru all stages, enable auto close, commit, and pr" for feature823. This authorizes the existing local-closure and draft-PR workflow, not the held concrete operator choices.
**Decision**: Stage1 closed as "local: gates and check green, not merged" after six landed/reviewed tasks,3924 passing configured tests and dkify check green on5eed5d752757032f0b8d80380ef0fca8f07a20d1. Draft PR830 targets main. No runtime state changed, merge SHA or remote CI success is claimed.
**Boundary**: T006 needs actual scoped packet/contact authority and Stage1 merge/validation. All later owner gates, unknown rights/hosted/delta/preservation holds and the release/core/dependency policy remain. The recorded review-output incident does not become an assertion that every process output was private.

## D-20261022-public-readiness-final-pr — automatic continuation

Nick instructed: “sqaush 830, then proceed to /dk-build with auto commit, all stages and pr at the end autoclose dont ask”. Squash830 is authorized and completed after green checks. Continue preparation with automatic task commits, green local stage closure and one final PR; this overrides routine per-stage questions/PRs. Record real evidence and unavailable contact/content/rights facts honestly. Retain unapproved refs/worktrees and preserve separate package/release limits. No invented signer, monitored contact or content clearance follows from automatic execution.

## D-20261022-public-readiness-local-stage3

Nick’s automatic build/local-close instruction applies to Stage3 exact source preparation. The unchanged full gate passed3984tests/0skips and dkify check at6056ecf2; stage3-exit.json binds run20261022T215518-4fc7c4. Locally closed, not merged. Container proof uses isolated fixtures and explicitly attributed helper/composed evidence; it does not establish final real-head or exposure clearance. Continue bounded distribution/onboarding/review; retain missing operational/community facts, rights/content and later exposure gates. One final integration PR remains authorized.

## D-20261022-source-payload-hook-replan

Real Hatch1.32.4 archive controls disproved selection-only exclusion of root/ancestor Git/Hg ignore files. Within Nick’s authorized reversible build preparation, add scoped T034 before T012: a supported sdist-only custom hook using existing Hatch dependency prevents forced ignore-file inclusion and remains in source rebuild payload as build metadata, excluded from wheel. This technical replan replaces the prior no-hook assumption; no gate/payload exception, runtime/startup/API/dependency/version change, rights waiver or publication authority. Preserve actual failed evidence and pending work; independent review plus actual poisoned-parent/rebuild controls and unchanged full gates decide completion.

## D-20261023-public-readiness-local-stage4
Nick requested automatic commits/local stage closure and one final PR. Stage4 source at3d42cc16 passed full configured gate and dkify check after T035 repaired a host-metadata fixture failure; see feature823 verification/stage4-exit.json. Close locally without merge/publication evidence. Exact canonical stamp/runtime/license/user-file controls remain; missing operational/security/rights and later authority/post-merge/cutover boundaries stay open.

## D-20261023-public-readiness-local-stage5

Nick's automatic local-close instruction applies after T013 source onboarding proof and unchanged full gate4004passed/0skipped402.31s plus dkify check at eca2c226. Stage5 closes locally, not merged; current restricted access and missing community/security facts remain explicit. Continue bounded scanner, technical-rights and workflow/settings proposal work without inventing final rights, effective isolation or exposure authority.

## D-20261023-stage6-private-review — Scoped private Stage6 review continuation

**Authority**: The owner stated, “continue to proceed, approved to make changes until stage is completed”, after the private-review boundaries were described. The exact statement and scoped interpretation are retained in [the feature authorization](../specs/823-public-readiness/verification/stage6-authority.json).

**Scope**: Actual private within-repository history and repository-hosted review for Stage6 may proceed. External private examples, home/DK-OS/other repositories, held-work mutation, credential probing/rotation, invented rights/contact facts, policy activation, retirement and publication remain outside that continuation. The existing SC-007 rule retains every unresolved or unreviewed affected-exposure hold. Local review-stage closure does not supply later operational facts or clearance.

## D-20261024-core-line-budget-20000 — Core line budget raised to 20,000

Nick ruled on 2026-10-24, reviewing PR #881: "increase budget to 20000". `CORE_LINES` in `tests/acceptance/test_budgets.py` goes from 18,350 to 20,000 non-blank Python lines in `src/dkify`. Main was at 18,338, and the batched fixes from the 2026-10-24 issue review (task rebegin and declared-only verify first) need room. This supersedes the 18,350 figure. #740's proposal to bring the budget down to 12,000 or less stays an open 4.0 question.

## D-20261021-task-owns-declared-paths — a task owns its declared paths, its spec directory and the tick (2026-10-21)
**Decision**: feature 825 (#754, #752). When a row declares paths, `task verify` commits, and a red verify or `task abandon` rolls back, only changes to those paths, the feature's own spec directory and the tick. Any other path changed in the task window is left as it is (content and staged state), named in the output and recorded in the attempt as `unowned`. A row with no declaration clause keeps the old rule (every change in the window) and warns.
**Why**: other sessions edit the same checkout. On 2026-10-21 a reproduction committed another session's staged and unstaged edits under the task, and a red verify reverted another session's edit in place. The declaration clause is already required by `/dk-tasks` and drives the graph, swarm and plugin gates; a hook-side edit log would cost lines, miss shell writes and strain the 80 ms hook budget.
**Consequences**: a consumer whose rows under-declare sees a warning and an uncommitted file instead of a silent commit (UPGRADING.md; the PR asks Nick). A foreign edit to a declared path is still indistinguishable from the task's own.
**Superseded (2026-10-25)**: feature 825 merged its swarm stage only (#864; T005–T007 were not built). #881 (intent 024) implemented task ownership as `[verify] undeclared` = `new` (the default) | `leave` | `commit`. `new` also commits an undeclared new unstaged file on green, and never removes it on red. `leave` is this decision's rule. Undeclared sync-managed files are foreign in both modes.

## D-20261021-swarm-never-stashes — swarm prepare never touches the lead's tree (2026-10-21)
**Decision**: feature 825 (#756). `swarm prepare` no longer stashes. Lanes start from HEAD as before. `git merge --no-ff --no-commit` refuses a lane whose merge would overwrite uncommitted work or absorb staged changes, and `swarm merge` keeps that lane (`merge_failed`, branch kept, paths named). With `[gates] lane`, the merged head's full gates do not run while the tree holds uncommitted or untracked work; the run is `unverified` with that reason until `swarm merge --run` passes on a clean tree. A run an older dkify prepared with a stash gets the restore command, never an automatic apply.
**Why**: the stash hid another session's work for the whole wave and could not be restored once that session kept writing (reproduced 2026-10-21). git's own merge refusals protect foreign work without it (822 research R2). Removing it also removes about 50 core lines.
**Consequences**: L-20261018-no-tracked-writes-mid-swarm is dropped. A temporary clean worktree for the full gates stays a follow-up if the dirty-tree refusal proves too strict.
## D-20261021-due-lines-in-verification — dated follow-ups are checkbox lines in verification notes (2026-10-21)
**Decision**: feature 826 (#757). A time-based follow-up of a sign-off is a line `- [ ] Due <ISO 8601 time> — <what>` in the feature's `verification/<TID>.md`, ticked (`- [x]`) when done. `dkify stage status` lists every open one from every note of the feature, oldest first, marks the overdue ones, and lists an unreadable time rather than dropping it. A bare date is due at the end of that UTC day. dkify only reads the lines; `/dk-stage defer` tells agents to write them.
**Why**: #757's 24 h re-check lived as prose in a note and nobody saw it was due. A note can hold several follow-ups, each needs a done state, and checkbox rows are the grammar agents already write.
**Consequences**: `stage status` gains the `due` key and lines before the Next action; its exit code does not change. Notes written before this have no due lines and show nothing.

## D-20261021-stale-plan-by-ids — the build plan is stale when it does not name a task (2026-10-21)
**Decision**: feature 826 (#757). `dkify stage status` reports the task ids in `tasks.md` that `build-plan.md` does not name, singly or inside a range (`build_plan_missing`, `null` without a plan), and the ids no stage's task range contains (`unstaged`). `/dk-build` re-runs `/dk-analyze --for-build` on the first, `/dk-stage replan` on the second.
**Why**: every `task verify` commits a tick in `tasks.md`, so "tasks.md is newer than build-plan.md" by commit time or mtime is true after the first landed task. A review row added mid-build was invisible to status and to every stage close (reproduced 2026-10-21).
**Consequences**: an edit to an existing row's lane or dependencies is not detected; the build lead still judges those.

## D-20261021-zero-tags-told-early — keep check fail-closed on zero tags; say so before it fails (2026-10-21)
**Decision**: feature 826 (#758). `dkify check`'s tags leg is unchanged. When no active error-severity tag exists and `check.require_tags` is not false, the AGENTS block says `dkify check` fails its tags leg until one is active and names both fixes, doctor reports one warning, `/dk-build` stops before any code when check's tags leg fails for want of a tag, and `/dk-constitution` says it when it ends with none. With every tag inactive the block says no tag is active instead of rendering an empty table.
**Why**: the zero-tag failure is intended and tested (triage of 2026-10-21), but the context presented it as a normal state and a build ran six stages before CI said otherwise.
**Consequences**: doctor exits 1 on such a project where it may have exited 0 (UPGRADING.md). A project that opted out (`require_tags = false`) sees no change.

## D-20261025-rocksteady-grouping — five incidents, five features (2026-10-25)
**Decision**: the incidents routed on 2026-10-24 are planned as 828-swarm-wave-integrity (#787 and #873, then #783; two stacked stages), 829 (#785, gate budget), 830 (#824, stage status), 831 (#825, the CI template) and 832 (#823, CLI-only A2A, Stage 0 only). #796 is closed by #902 (`taskrun.py:272-284`) and gets no plan.
**Why**: #787, #873 and #783 share the swarm's state (manifests, lanes) and test fixtures; the other three touch disjoint code (`budget.py`, `stage.py`, the CI template) and merge in any order as separate PRs. One feature with stacked stages would make each wait on the others for no code reason.
**Consequences**: five planning sets and five numbers exposed to collision with numbers taken elsewhere (`dkify feature rename` fixes a collision). Every branch appends here; `.gitattributes` gives this file `merge=union`.

## D-20261025-swarm-active-record — one record tells the hook which wave is live (2026-10-25)
**Decision**: feature 828 (#787). `swarm prepare` writes `.dk/runs/swarm-active.json` (per prepared run: feature, lead branch, base, `tasks.md` path, each lane's declared paths); `swarm amend` extends it; merge and abort remove the run's entry. The plan-gate hook reads only this file, and checks `swarm.json` only on the path where it would block or warn.
**Why**: the hook budget is 80 ms; globbing every run's manifest scales with the number of waves (over fifty on Nick's 008). The manifests stay the truth; the record is derived and safe to lose.
**Consequences**: a run prepared by an older dkify has no record and no guard.

## D-20261025-lead-guard-scope — block lead edits to lane files; warn once about lead commits (2026-10-25)
**Decision**: feature 828 (#787). While a wave is live, plan-gate blocks (exit 2) an edit in the lead checkout, on the lead branch, to a path a lane declares or was amended to, naming the task and the way out; it tells the agent once per session per run, without blocking, about history-changing git commands (commit, merge, cherry-pick, rebase, reset, revert, am, pull) and edits of the feature's `tasks.md`. `guards.plan_gate = "off"` turns it off.
**Why**: an edit to a lane's file always becomes a merge conflict or a lane verified against another base; a lead commit to unrelated files (a deferral, a lesson) is often legitimate.
**Consequences**: new plan-gate block text (a consumer-visible message); shell-write detection stays best effort, as plan-gate's.

## D-20261025-own-row-merge — the merge adopts a lane's own-row edit the lead left alone (2026-10-25)
**Decision**: feature 828 (#787, #873). `dkify swarm amend --run R --task T --add-file P` records an approved declaration in `swarm.json` (`amendments`) and the lane's row. At merge, recorded amendments are always added to the target's row, and a lane's edit of its own row is adopted when the target's copy of that row is unchanged since the wave's base; both land in the tick commit. Other lane edits to `tasks.md` are still named and dropped.
**Why**: git's three-way rule applied per row; amendments are additions and never conflict. Nick restores the dropped row by hand after every single-task wave of dk-alchemy-v3 (39 waves, comment on #873).
**Consequences**: `swarm.json` gains an optional key; the merge's `--json` result gains `adopted` and `amended`.

## D-20261025-nudge-wave-rail — the nudge holds while a lane is alive (2026-10-25)
**Decision**: feature 828 (#783). While a prepared wave of the active feature has an unfinished lane whose last sign of life (manifest creation, board line, lane attempt) is under an hour old, the stop-hook nudge holds with rail `wave`: no model call, no history row (so not counted toward `max_consecutive`), no human notice. The packet leaves the wave's rows out of `runnable` and shows each lane.
**Why**: the lead is woken by its workers' completion; a nudge or handoff during the wave is noise, and the false handoff of #783 stopped a working build. The hour bounds a dead worker.
**Consequences**: a fixed constant, no configuration key; packet gains `wave` and `counts.in_wave`.

## D-20261026-worker-path-hint — the guard speaks to the worker, the report notices a leak (2026-10-26)
**Decision**: feature 835 (#840). The wave guard's block message also names the lane worktree path for the blocked file and says a relative path resolves against the lead's checkout; `swarm report` warns when a lane's diff is empty and the lead's tree changed a file that lane declares; the brief and the two skills state the absolute-path rule. The hook cannot tell worker from lead, so nothing is blocked beyond #910's guard.
**Why**: dkify does not own the file tools' path resolution; the failure shows as a block aimed at a lead or, for an undeclared file, as nothing at all.
**Consequences**: about +12 core lines; the leak is detected and explained, not prevented in the tool.
## D-20261025-ci-pin-at-render — `dkify init` writes the CI's dkify commit into `dk.yml` (2026-10-25)
**Decision**: feature 831 (#825). The seeded workflow names the dkify commit it installs as a literal 40-hex in `jobs.check.env.DKIFY_COMMIT` and on the dkify checkout's `ref`; `dkify init` replaces the packaged template's commit with its own build commit (unstamped, it keeps the template's, a real commit with build inputs, and says so). `.github/dkify.pin` is still written and the job fails when it disagrees.
**Why**: a ref read from `.github/dkify.pin` at run time is a step output no reader, reviewer or dk-os probe B3 can see; B3 was disproven on f87126ed for exactly that ("moving ref: data-kinetic/dkify@${{ steps.pin.outputs.sha }}"). The platform templates read the pin file, so it stays.
**Consequences**: upgrading CI's dkify edits `DKIFY_COMMIT`, the checkout's ref and the pin file (or delete both files and re-run `init --ci`). Existing `dk.yml` files are untouched. Doctor's `ci-pin-mismatch` reads the new line unchanged.

## D-20261025-ci-hash-locked-install — CI installs dkify with every download hash-checked (2026-10-25)
**Decision**: feature 831 (#825). The seeded workflow pins every action to a commit and uv to a version with its checksum, builds the wheel with the pinned commit's `containers/dkify/build-constraints.txt --require-hashes`, installs runtime dependencies from its `uv.lock` export with `pip --no-deps --require-hashes` and the wheel with `--no-index`, as the release image does. A commit without the build constraints (before 75c944f1) is refused with a message.
**Why**: dk-alchemy's direction (no unpinned network install); `uv tool install ./.dkify-src` resolved the build backend and PyYAML unhashed. The hashes already live in every pinned commit since 75c944f1.
**Consequences**: CI cannot install a dkify older than 75c944f1. Moving `.github/uv-version.toml` also moves the template's uv version and checksum (a test fails until both move).

## D-20261025-ci-token-diagnosis — a failed dkify checkout names DKIFY_TOKEN (2026-10-25)
**Decision**: feature 831 (#825). A step that runs only when the dkify checkout failed prints an `::error` naming `DKIFY_TOKEN`, the token that was used and the access it needs; `dkify init` always says, when it writes `dk.yml`, that CI needs the secret while dkify's repository is private.
**Why**: git's "Repository not found" named nothing to fix (#825). The default token reads only its own repository, inside data-kinetic too (dk-web-v3's `dk.yml`, DKMKTG-44), so the note is not limited by origin. Diagnosing after the fact keeps the repository name out of `run:` lines (B3) and adds no request to a passing run.
**Consequences**: one more `init` line; no pre-check request. A GitHub App token path is left to the owner (feature 831 plan, For Nick).
## D-20261025-pin-dispatch-in-cli — a pinned repo's build is chosen in `cli._run`, not in the hook shim
Feature 849 (#901, intent 029). `cli._run` resolves the repo's dkify pin (`[dkify] pin`, then `.github/dkify.pin`, then `dkify-tools.json`) and execs a kept build under `<DKIFY_HOME>/versions/<sha>/` when the pin is another build. `versions`, `setup`, `upgrade` and `doctor` stay on the machine build.
**Why**: TOML, JSON and worktree reading are reliable in Python and fragile in sh. Measured startup through the shim is 10–20 ms, so one extra exec stays inside the 60 ms and 80 ms budgets, and only pinned repos pay it.
**Consequences**: a pinned build that is absent makes every dkify call there exit 2 with `dkify versions add <pin>`, never a silent fallback.

## D-20261025-install-impact-reuses-upgrade — install-time impact comes from `dkify upgrade` and `inherited-change`
Feature 849 (#901). Over an existing install, `install.sh` shows each repo's pin status and the settings that change because a packaged default changed (`config.review`'s `inherited-change`), each with the `.dk/config.local.toml` line that keeps the old value. It applies through `dkify upgrade --apply` for trusted refs. For `DKIFY_SOURCE`, or an installed build without `upgrade` (3.10.0), it uses a read-only `setup --sync-all --plan` from the candidate. The intent's hand-kept behaviour-changes register is dropped.
**Why**: default changes are already detected, and consent, journal and rollback already exist; a register would duplicate them and drift.
**Consequences**: behaviour changes that are not settings (a patch format, for example) are still the job of UPGRADING.md and CHANGELOG. The owner ruled on 2026-10-25 ("Warn and make clear … but proceed anyway"): the install warns clearly with the listing, then proceeds, with no consent gate.
