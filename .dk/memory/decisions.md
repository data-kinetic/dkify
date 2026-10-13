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
