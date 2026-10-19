# Decisions

New decisions are files in `.dk/memory/decisions/` (`sh "$(dkify path --packaged scripts/decisions.sh)" new "<title>"`); the entries below stay as they are, and its `show D014` still finds them.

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

## D020 — `feature new` counts the specs at every branch tip it holds, read in one batch (2026-10-18)
**Decision**: feature 676 (#704) rewrites `features.taken_numbers()`.
- It reads `.dk/specs/` at every local and remote-tracking branch tip, and at every origin live tip the clone holds.
- One `git cat-file --batch-check` asks whether each distinct tip is here and what its `.dk/specs` tree is. One `git show --no-color` then lists the distinct trees. `paths.git` gains `input` for the batch.
- It also counts the spec directories on disk in this clone's other worktrees (`git worktree list --porcelain`).
- Spec names parse with `FEATURE_DIR` (any width). Branch names keep `FEATURE_REF`.
**Why**: rocksteady reissued 003. The spec was on `feat/dkdevops-418-…`, whose name carries no number, and v3.8.1 read specs only at `origin/HEAD`.
- On dkify's own clone (153 refs, 24 distinct spec trees), per-ref `ls-tree` took 152 processes and 1,073 ms. The batch takes 3 and 50 ms.
- `675-release-image` exists here only as a local branch, so local tips count too.
**Consequences**: at most 7 git calls, whatever the number of refs, and at most +20 core lines. A treeless partial clone may fetch trees on demand until `paths.git`'s 30 s timeout, and is then warned. `--no-lazy-fetch` would break Apple Git 2.39. Branch names carrying issue numbers (`fix/673-…`) still count, which is why dkify's features are numbered 674 and up. That is left for a separate decision.

## D021 — A live branch `feature new` cannot read is named in a warning, never a refusal or a fetch (2026-10-18)
**Decision**: when `git ls-remote` lists origin branches whose tip commits the clone does not hold, `feature new` prints one warning. It names every such branch (`branches` in JSON) and says to fetch to check them. It still creates the feature and exits 0. dkify never fetches on its own. `/dk-specify` tells the agent to `git fetch origin` before `feature new`.
**Why**: #704 asks for a warning that names the head ("never pass silently"), and the offline case already warns and proceeds. A refusal would block every stale clone. A fetch inside `feature new` writes refs and adds network time to a step that otherwise only reads.
**Consequences**: a number can still collide if the warning is ignored. The repair stays a hand renumber until `feature rename` (#705) exists.

## D022 — Decisions are one file each, cited as `D-<date>-<slug>`; the index is computed, never committed (2026-10-18)
**Decision**: feature 677 (#706) records each decision as `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`, id `D-<yyyy-mm-dd>-<slug>`, written by a packaged script, `sh "$(dkify path --packaged scripts/decisions.sh)" new "<title>"`; its `list` and `show` compute the index from the files on every call and write nothing. Commands cite decisions by that id. The same date and slug is refused in one checkout and surfaces across branches as git's add/add conflict.
**Why**: two branches that add different files merge with nothing to resolve, while two appends to one file conflict (677 research R1, spikes E1/E2); a committed index would conflict like the file it replaces; ids need no counter, so nothing reuses `features.taken_numbers` (#704).
**Consequences**: ruling of 2026-10-18 (DKOSPLAT-122): the core command (+95 lines, research R2) does not fit the budget, so 677 takes research R3's fallback, a POSIX sh + awk script in `share/scripts/`, which adds no core line. It has no `--json` and no events, and Codex gets no allow rule for it (a script path cannot be a stable `prefix_rule`; it prompts as `stage-evidence.sh` does), so FR-014 is not met. A `dkify decisions` core command stays possible later, if the owner raises the budget for it. This entry and the reserved D015–D026 are among the last numbered ones in this repository.

## D023 — The numbered `decisions.md` stays, read only, and never gets `merge=union` (2026-10-18)
**Decision**: no dkify command migrates, rewrites or deletes an existing `.dk/memory/decisions.md`; the decisions script's `show D014` (also `D14`, `d014`) resolves its entries, and `list` reports a number used twice. `init` stops seeding the file in new projects. In this repository only header line 3 changes, to point at the new place.
**Why**: a migration would give every open branch that still appends to it a modify/delete conflict (674, 675, 676 and 678 today) and rewrite text other records quote; union merged two different D015 entries into a silent duplicate (677 spike E6), where a conflict at least makes a person look. Header line 3 merges cleanly with tail appends (spike E8).
**Consequences**: numbered entries reserved on open branches (D015–D026) land as they are, with keep-both tail conflicts as today and no renumbering; decisions made after 677 lands are files.

## D024 — Lessons merge with git's union driver through a dkify-owned `.gitattributes` block (2026-10-18)
**Decision**: `dkify sync` (and `init`) keeps a marked block in `.gitattributes`, the same on every branch at one dkify version, giving `.dk/memory/lessons.md` `merge=union`; lines outside it are the project's, a pattern the project already sets is left out of the block, a symlink is refused, and `taskrun.SYNC_MANAGED` gains `.gitattributes`. dkify's own repository commits the render.
**Why**: lessons have no ids, and union keeps both sides' appends on merge and rebase (677 spikes E4a, E4d); an identical block added on two branches merges cleanly (E7); one file per lesson would break the curated file and MEMHY's 200-line cap. 3.x keyed its union lines on the pattern so a user's line wins (`release/3.0` `ensure_gitattributes`).
**Consequences**: a lesson removed next to another branch's append comes back after the merge (E4b); UPGRADING says so. Feature memory keeps the swarm lane merge (#462) and gets no union line.

## D025 — A feature's head is NOT VERIFIED when no recorded full run covers its base on the default branch (2026-10-18)
**Decision**: feature 678 (#708) keeps one line per run of every configured gate on a committed head in `.dk/runs/full-gates.jsonl`, per checkout. `dkify gates run` writes it when the tree is clean apart from dkify's own `.dk/` pipeline files, with no `--only` and no `--base`; `swarm merge` writes it for its full-gates run. Task attempts `done` without `lane_gates` also count, each for its commit. `gates.merged_head()` takes HEAD's current base, `merge-base HEAD <default>`. A run covers that base when its head lies on the ancestry path from the base to HEAD, both ends included. The newest covering run whose verdict is pass, fail or timeout decides. When the feature has runs and none covers the base, the head is NOT VERIFIED. `dkify tasks` (`merged_head`), `stage close` (exit 2), the dashboard and the `report log` PR digest say so. `dkify check` and `swarm prepare` do not.
**Why**: a merge of the default branch and a rebase onto it both move the base, while a sibling merge, lane merges and main moving on do not; 11 scenarios check this in the feature's research.md R2. Walking first-parent merges misses a rebase. A swarm merge's full run and a full task verify already ran every gate, so counting them gates no head twice.
**Consequences**: a fresh clone has no records and shows no flag, and the PR's CI stays the backstop. A feature that merged main before the upgrade shows NOT VERIFIED until one `dkify gates run`. A red swarm full run is still reported only by #666's line.

## D026 — `dkify gates run` is the merged head's full run; `dkify feature update` waits for a core-line ruling (2026-10-18)
**Decision**: the default path after bringing a feature up to date is a merge (or rebase) of the default branch, then `dkify gates run` in the foreground with `verify_timeout_ms`. `/dk-build` step 6 and `/dk-implement` say so. A conflicted merge stops and is reported, never resolved by the agent. On a clean full run, `gates run`'s changed-only gates check the branch's diff since the base. `dkify feature update` (fetch, merge, stop on a conflict, then every gate, then record) is specified in the feature's `contracts/cli.md` and held behind an owner ruling on `CORE_LINES`.
**Why**: the check costs about 45 core lines against 101 free at `f6212585`, of which PR #712 claims about 61. `feature update` adds about 40. The objective, NOT VERIFIED until a green full run, is met without it. A budget raise is an owner ruling in its own PR (D004), never part of a feature.
**Consequences**: a ruling un-holds T014–T016 of feature 678. Without one, the two commands stay the documented path.
