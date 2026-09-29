# Research — 030-dkv3-fortnight

**Date**: 2026-09-28 · **Run**: `2026-09-28T09-57-42Z-dk-plan-c857d0a32dc7` (dkify auto)
**Checked against**: `HEAD` `0718ce7` (branch base `8060639`; `origin/main` `5a9c3ec`)

The brief (`briefs/00-dkv3-dkify.md`) carries a verified reuse map per stage. This file does not
repeat it. It records (a) what was re-checked against the code at planning time, (b) the two
places where the brief has drifted from the code, and (c) each decision the plan makes that the
spec leaves open. Every decision is an autonomous assumption of this `dkify auto` run.

## R0 — Anchor re-verification

Every reuse-map anchor in the brief was re-checked with `grep -n` on `HEAD`. All resolve. The
results matter mostly for `/dk-tasks`, so the line numbers are listed here once:

| Stage | Anchor | Found |
|---|---|---|
| 1 | `"stage_maps_to": "cycle"` | `src/dkify/scaffold/init.py:140`, `.dk/config.yaml:51` |
| 1 | `DEFAULT_CYCLE`, `_STATE` → `"Done"` | `plane/sync/generate.py:28-30` |
| 1 | `_state_id_for` (`"done" if task.done`) | `plane/sync/diff.py:52-54` |
| 1 | `STATE_CANDIDATES`, `require_writable`, `_map_states` | `plane/schema.py:16,58,70` |
| 1 | `_guarded_write`, `create_work_item`, `patch_work_item`, `create_epic`, `patch_epic` | `plane/client.py:78-99` |
| 1 | `Feature.stage_ref` (0 callers), `STAGE_RE` | `plane/local/artifacts.py:64,26` |
| 1 | `maptable.upsert`, `reconcile._execute`, `hydrate._stage_status` | `maptable.py:89`, `reconcile.py:76`, `hydrate.py:407` |
| 1 | CI never runs the client's 18 test files | `.github/workflows/ci.yml:93` installs only `.[dev]` and the distributor |
| 2 | `SCHEMA`, `STAGE_STATES`, `_HEADING`, `Stage.closed`, `to_dict`, `read_stage_status` | `pipeline/stage.py:21,24,33,61,108,151` |
| 2 | `feature_app` has `publish` and `sync` only | `feature_cli.py:16,45` |
| 2 | `is_ancestor(root, commit, rev)` | `pipeline/gitops.py:728` |
| 3 | `PLAN_BEFORE_EDIT_HOOK`, `CLAUDE_HOOK_SCRIPTS` | `agents/claude.py:58,350` |
| 3 | `feature_context` sources `requested/branch/only/latest` | `mcp/tools.py:43-71` |
| 3 | `DK_TASK_ID`/`DK_FEATURE` only in the gate env | `pipeline/implement.py:1524` |
| 3 | `child_environment`, `declared_paths`, `declared_outputs` | `runtime/invoke.py:211`, `graph/build.py:101`, `pipeline/retry_policy.py:17` |
| 3 | `get_feature_dir`'s `ls -td … \| head -1` guess | `.dk/scripts/bash/common.sh:80` |
| 4 | `envelope`, `_WIRE`, `content_hash` | `run_sync.py:40,52,213` |
| 4 | `enqueue`, `_already_queued`, `_spawn_sync`, `sync` | `operational_sync.py:56,100,146,257` |
| 4 | the swallowing `except` in `save` | `ledger/store.py:80-91` |
| 5 | `banned_phrases` (0 callers), `load`, `_parse`, `migrate_principles` | `attribution.py:290,237,218,151` |
| 5 | `commit`, `save_attempt`, `merge` | `pipeline/gitops.py:350,382,646` |
| 5 | raw commits | `execution/worker.py:176`, `project_cli.py:97`, `mesh/backends/git.py` |
| 5 | tag check in CI | `.github/workflows/ci.yml:110`, `templates/scaffold/github-ci.yml:60` |
| 5, 6 | doctor codes | `DK056` in use (#479); `DK057`–`DK064` reserved by spec 016 (`016-marketplace-plugins/contracts/cli.md`, #497); 030 reserves `DK065`, `DK066` |
| 6 | `shutil.copy2` in recover | `implement_cli.py:740` |
| 6 | `record_blockers`, `_DEFINED_BLOCKER_RE` | `pipeline/implement.py:334,275` |
| 6 | whole-file hash in the hand-edit warning | `scaffold/upgrade_steps.py:1038-1049` |
| 6 | `claude_pointer` / `context_files` (DK028) | `doctor_checks/agents.py:249,398`; registered `doctor_checks/__init__.py:84` |
| 6 | `attribution.md` template and this repo's copy | byte-identical (`diff` exit 0) |
| 7 | `run_sync_schema(binding)` | `enrollment.py:165` |
| 7 | `PINNED` (4 files) | `.dk/scripts/check-frozen-schemas.py:11` |

## R1 — Where new schemas are generated (brief drift, corrected)

- **Decision**: `dk.stage-status.v2` and `dk.run.sync.v3` are registered in `dkify.schemas`
  `EXPORTS` (`src/dkify/schemas/__init__.py`, beside `dk.stage-status.v1` at line 611 and
  `dk.run.sync.v2` at 609). `python -m dkify.schemas` writes them, and the drift gate in
  `tests/test_schemas.py` covers them.
- **Rationale**: the brief's file map names `scripts/generate_v2_contracts.py`. That script
  rewrites `*.v1` contract names to `*.v2` for five run and execution contracts. It does not
  generate `dk.stage-status.v1`, which already comes from `EXPORTS` via
  `feature_sync.stage_status_schema()`. Using the script would create a second generation path
  (`[NODUP]`).
- **Alternatives**: extend `generate_v2_contracts.py`, which is wrong because it converts
  names and does not build schemas.
- **Effect on the file map**: Stages 2 and 7 touch `src/dkify/schemas/__init__.py`, not
  `scripts/generate_v2_contracts.py`. It is a two-line registry file, and each stage adds a
  different key, so they are still parallel-safe. A rebase is at most an adjacent-line merge.

## R2 — What `Stage.closed` returns (brief drift, spec wins)

- **Decision**: `Stage.closed` stays `self.mark == "✅"`. New properties are `Stage.closure`
  and `Stage.verified` (`closure == "verified"`).
- **Rationale**: brief §77b acceptance 5 says "`Stage.closed` keeps returning verified or
  claimed". Clarification Q1 (FR-024) replaced that: v1's `state` and exit-gate `met` come from
  the mark, and "verified or claimed" would re-open unverifiable stages in a shallow clone. The
  spec is the later, clarified source.

## R3 — Plane Done guard: resolving by state group

- **Decision**: `schema._map_states` also returns `completed_ids`, the ids of every state whose
  `group == "completed"`. When no state carries a `group` key (older Community builds), it
  falls back to the ids matched by the existing `done` name candidates. The guard in
  `client._guarded_write` checks the `state` field of the payload against `completed_ids`. It
  raises `DoneStateRefused(ConfigError)` before calling `fn`, so no HTTP request is made. The
  client is built with the schema cache, so every write path (push, populate, move, handover,
  lifecycle) passes through the same check.
- **Rationale**: FR-014 says "resolved by group, falling back to name candidates". Putting the
  check in the one write gate covers every path without per-command code.
- **Alternatives**: a guard in the planner (`build_plan`) only. That misses
  `move`/`handover`/`lifecycle`, which do not plan.
- **Test**: a fake client with groups present, and one with groups absent (A-001).

## R4 — Verifying: config homes

- **Decision**: `STATE_CANDIDATES["verifying"] = ["verifying", "in verification",
  "validating"]`. The init defaults gain `plane.labels.verifying: "dk:verifying"` and
  `plane.state_map.verifying: "Verifying"` plus `verifying_label_fallback: true`, beside the
  existing `review` / `review_label_fallback` pair (`init.py:129,136-137`). `require_writable`
  requires `todo` and `doing` only.
- **Rationale**: the brief says "mirror `review_label_fallback`". That is a config key read by
  the command body, not a Python symbol. The same shape keeps one pattern.

## R5 — Stage source for the Plane client

- **Decision**: `artifacts.py` gains `load_stage_view(feature_dir)`. It runs `dkify feature
  verify <F> --json` with `subprocess.run(..., timeout=30)` when `shutil.which("dkify")`
  resolves, and reads `stages[].{id,title,task_ids,closure}`. Otherwise it keeps `STAGE_RE`
  headings and sets `task_parents_mapped = False`. The push report carries
  `stage_source: dkify|headings` and `closure_source: evidence|mark`.
- **Rationale**: the vendored client runs in its own venv and cannot import dkify. The CLI's
  JSON is the one stage parser (FR-006, FR-012).
- **Before Stage 2 merges**: `dkify feature verify` does not exist, so the call exits 2 (typer
  "No such command"). The client treats any non-zero exit as "unavailable" and falls back to
  headings, with the reason in the report.

## R6 — Stage evidence sources and the default branch

- **Decision**: the evidence resolution order is:
  1. explicit `--sha/--ci-url/--ci-conclusion`, which gives `source: manual`, or `source:
     actions` when `GITHUB_RUN_ID` is set and no `--ci-url` was given;
  2. `--pr N` through `gh pr view N --json mergeCommit,url,state`, then `gh run list --commit
     <sha> --json url,conclusion,workflowName,status` (`--workflow W` filters by name). This
     gives `source: gh`.

  When `gh` is missing or unauthenticated, or the PR is not merged, the command exits 2 and
  names the remedy. The default branch is `git rev-parse --abbrev-ref origin/HEAD`, falling
  back to `main` (FR-022). Ancestry uses `gitops.is_ancestor(root, sha, rev=default)`. Object
  presence uses `git cat-file -e <sha>^{commit}`.
- **Rationale**: this matches brief A2/A4. Each subprocess has a timeout (30 s). A missing
  object gives `unverifiable`, never a guess.
- **Aggregate conclusion**: when several workflow runs exist for the SHA and there is no
  `--workflow`, any `failure|cancelled|timed_out` gives `failure`. All `success` (or `skipped`),
  with at least one real `success`, gives `success`; all `skipped` is not success and is
  recorded as `skipped` (review of #507). Any run still in progress exits 2 with "CI still running". An empty list
  exits 2 with "no CI run for <sha>" (FR-004).

## R7 — Plan gate: resolution in bash, parity with `feature_context`

- **Decision**: the hook resolves the feature in bash:
  1. `$DK_FEATURE` if its directory exists (`requested`);
  2. `feature/<name>` from `git branch --show-current` if `.dk/specs/<name>` exists (`branch`);
  3. exactly one spec directory (`only`);
  4. otherwise none. It never uses `latest`.

  The branch-plan test is `base=$(git merge-base HEAD origin/HEAD || git merge-base HEAD main)`,
  then `git diff --name-only "$base" -- .dk/plans .dk/bugs .claude/plans` plus `git ls-files -o
  --exclude-standard` under the same paths. It keeps `.dk/plans/*.md` other than README,
  `.dk/bugs/*/report.md`, `.claude/plans/*`, `todo.md` and `*.plan.md` (A-004). With no git
  (`git rev-parse` fails), no merge-base, or no `dkify` on PATH, it falls back to the T131
  project-wide rule and prints one stderr line (FR-030).
- **The parity test** (`tests/test_plan_hook.py`) builds fixtures for requested, branch, only
  and latest. It runs the hook in a `DK_PLAN_HOOK_RESOLVE_ONLY=1` mode that prints the resolved
  feature and exits 0, and compares the output with `mcp.tools.feature_context`, mapping
  `latest` to none. This mode is the only new env knob. It is test-only and documented in the
  hook header.
- **Rationale**: the hook runs on every Edit and Write. Bash plus git keeps it within the
  300 ms p95 budget (FR-034). Python starts only when `DK_TASK_ID` is set.
- **`dkify feature context --json [--task T]`** returns `feature_context(root, feature)` plus
  `declared_paths` for the task, parsed with `graph.build.declared_paths` from that task's line
  in `tasks.md`. When the task declares nothing, the list is empty and the hook prints the
  FR-031 note.

## R8 — Run-sync recurrence (#483) and recovery (#484)

- **Decision (#483)**: `envelope(..., recurrence: int = 0)`. `keyed = content_hash([run,
  feature])` when `recurrence == 0`, else `content_hash([run, feature, {"recurrence": n}])`. So
  every stored and featureless key is unchanged (FR-035). `_already_queued` returns a
  tri-state: `queued`, `new`, or `recur(n)`. `recur(n)` means the matching key's row is
  `accepted` and a later `accepted` row (higher `rowid`) for the same run and destination has a
  different `mutation_id`. `n` is the count of accepted rows for (run, destination), as in
  A-005. `enqueue` then re-envelopes with `recurrence=n` and dedupes the result by its own key.
- **Decision (#484)**: `sync(root)` first calls `recover(root)`. For every
  `LedgerStore(root).index()` row that is ended, not a dry run, and has no
  `operational_run_sync` row for the bound destination, it calls `enqueue(root, run,
  detach=False)` and counts it as `recovered`. `enqueue` accepts `Run | Mapping`. `ledger/store.py`
  keeps the run and changes the message to name `dkify runs sync`. `busy_timeout` stays 5000.
- **Rationale**: this is the brief's reuse map. The row count is local and monotone. A longer
  lock timeout only moves the cliff.

## R9 — Attribution finalizer and trailer parsing

- **Decision**: `attribution.finalize_message(message, root) -> tuple[str, list[str]]` splits
  the trailer block with git's own rule. The last paragraph is a trailer block when every
  non-continuation line matches `^[A-Za-z0-9-]+:\s` (or contains `: `, as git does). This is
  implemented in Python and cross-checked in a test against `git interpret-trailers --parse`
  on the same fixtures. There is no subprocess on the commit path.

  The finalizer:
  - strips banned matches from the trailer block only;
  - warns on body matches;
  - removes every copy of the configured trailer and appends it once;
  - with `mode == "none"`, returns the message unchanged with no warnings.

  Callers print warnings to stderr as `attribution: stripped "<line>" (rule:
  .dk/memory/attribution.md)`.
- **Rationale**: A-006 says git supports trailer parsing wherever dkify commits. But running
  `git interpret-trailers` inside `gitops.commit` adds a process per commit to the hot path. A
  pure function with a parity test gives git's semantics without that cost (FR-040).
- **Alternatives**: shelling out to `git interpret-trailers --parse` per commit. Rejected for
  cost and for the error surface it adds to every commit site.

## R10 — `commit-msg` hook installation

- **Decision**: the hook body is a constant `COMMIT_MSG_HOOK` in `src/dkify/scaffold/hooks.py`
  (new, because `agents/claude.py` holds Claude-only hooks and this hook is agent-neutral).
  It is rendered to `.dk/hooks/commit-msg` as a manifest-tracked artifact.

  The installer:
  - resolves `git rev-parse --git-path hooks`;
  - detects a hook manager: `core.hooksPath` set, `.husky/`, `lefthook.yml`/`.lefthook.yml`, or
    an existing non-dkify `commit-msg`;
  - writes a 3-line shim (`exec .dk/hooks/commit-msg "$@"`) only when there is no manager;
  - otherwise prints the one line to add.

  `.dk/hooks/commit-msg`:
  - runs `dkify attribution check --commit-msg "$1" --fix` when dkify is on PATH;
  - otherwise prints one stderr line and exits 0.
- **Rationale**: this follows FR-043 and brief S5. A new module keeps agent-neutral hooks out
  of the Claude adapter. The file map adds `src/dkify/scaffold/hooks.py` to Stage 5.
- **Alternative**: `agents/claude.py` `CLAUDE_HOOK_SCRIPTS`. Rejected because the hook applies
  to every agent's commits, not only Claude's.

## R11 — ATTRB CI range

- **Decision**: the tag command is `dkify attribution check --ci`. With `--ci`, the verb derives
  the range from `GITHUB_EVENT_NAME` and `GITHUB_EVENT_PATH`:
  - `pull_request`: `origin/$GITHUB_BASE_REF..HEAD`, plus `pull_request.body` written to a temp
    file and checked as the PR body;
  - `push`: `before..after`; an all-zero `before` with no base exits 2.
  - Any other event, or no event outside CI, falls back to `--range
    "${DK_BASE_REF:-origin/main}..HEAD"`.

  A range that cannot be resolved exits 2 (FR-044). Before `dkify tag check`, `ci.yml` fetches
  the base with `git fetch --no-tags --depth=200 origin "$GITHUB_BASE_REF"` on `pull_request`.
  A full `fetch-depth: 0` clone is not needed.
- **Rationale**: a tag `run:` is a single shell string, so putting the event logic in the verb
  keeps it testable in Python. The brief's `run:` string (`--range
  "${DK_BASE_REF:-origin/main}..HEAD"`) remains the non-CI default.

## R12 — Hand-edited-block hash (#430)

- **Decision**: the manifest entry for `CLAUDE.md` gains `block_sha256`, the sha256 of
  `_generated_block(text)`. It is written whenever dkify writes the block. The warning fires
  only when a recorded `block_sha256` differs from the on-disk block. Old manifests without it
  give no warning; the next write records it.
- **Rationale**: FR-050. An absent key is additive, and the manifest schema number is
  unchanged, like the optional `contrib:` prefix precedent.

## R13 — Doctor codes

- **Decision**: Stage 5's `attribution` check is **DK065** and Stage 6's `context_claims` check is
  **DK066**, reserved now rather than allocated at merge time: spec 016 holds DK057–DK064
  (`016-marketplace-plugins/contracts/cli.md`, landed with #497) and DK056 is the DK-OS mesh
  check (#479), so "next free at merge" would have collided (review of #505). The symlink case
  reuses DK028 (FR-051).

## R14 — Tags

- **Decision**: no Available tag is activated by this plan.
  - `ATTRB` is added to `.dk/tags.yaml` and activated by Stage 5 in the same PR that ships
    `dkify attribution check`.
  - `TESTD` stays inactive: its `pytest -q` would make every `tag check` run the whole suite,
    which CI already does.
  - No other catalog tag matches the stack (no TypeScript, HTTP routes, frontend or tenancy in
    dkify's own code).
- **Rationale**: a `kind: command` tag whose command does not exist fails `dkify tag check` for
  every contributor (the NOLEAK and NOHRN precedent in `.dk/tags.yaml`).

## Open research carried forward (not blocking the plan)

- Staging `/v1/capabilities` returned 404 unauthenticated. Re-check it with a credential
  before the Stage 4 recording. If it is still 404, the recording covers bare-run envelopes and
  says so (US-13).
- Whether Plane Community v1.3.1 returns `group` on states (A-001). Both paths are
  implemented and tested, so the answer changes no code.
