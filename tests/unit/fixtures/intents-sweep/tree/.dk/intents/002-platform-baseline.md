---
id: "002"
title: "A green merge on main promotes the hub to staging without a person"
kind: "feature"
status: "complete"
owner: "Operator / Example"
created: "2026-11-02"
updated: "2026-11-04"
version: "1.0.0"
appetite: "three stages"
features: []
---

# Intent: from `dkify intent create` to a staging pin that moves on its own

This is the plan's first light, stages F1 and F2 (`common/plan/hub-target-plan.md` § First light). The factory (F3)
and the dkify public split (F4) are the next intents; the dkify *import* half of F4 is already on this branch.

## Outcome

Work in this repo starts at `dkify intent create` and is refused when it is over appetite. A pull request is green
or red in under ten minutes on the same gates `task verify` ran locally. A merge to `main` publishes a verdict with
image digests, and alchemy's updater moves `shared-staging` to it within 30 minutes with no one touching a cluster.
Operator notices because the staging pin moves on a Sunday and the PR comment tells him what it cost.

## Users and situation

When Operator (or an agent in his session) has a bounded change, he wants to write the intent and let the pipeline carry
it to staging, so that reviewing a diff and reading a soak record are the only human steps left.

## Current state (verified)

- `main @ c45080a`: feature 001 stages 1–4 (os-api, the 001 Runner, contracts, database, e2e). Verified by `git log`
  and `.dk/specs/001-governed-coding-delivery/stage-status.md`.
- CI on 2 Nov: 58 runs, 11 green, median 10.2 min; failures `dkify check` 6, clean-clone 6, lint/typecheck/test 4
  (`gh run list`; `common/assessment-2026-11-02.md`).
- Branch `002-platform-baseline`: `common/` holds the plan, spec and parked register; dkify imported with history at
  `packages/py/dkify` and in the uv workspace; `apps/factory`, `plugins/_template`, `catalog/`, `schemas/`,
  `harnesses/attention`, `infra/compute-node` stubbed; `ci.yml` is `replay` (PR, push to main) + `proof` (merge queue,
  nightly); `[gates]` includes `dkify check`; `dkify check` passes locally (config, sync, 20 tags, graph, harness).
- `dkify` has no `intent` verb (`dkify --help`, 3.10.1). The intent template exists (`dkify path templates/intent.md`).
- No verdict producer in the hub; alchemy's `APP_UPDATER_WIRED` is off; prd `targetRevision` all-zero; no soak records;
  only `edge-node` enrolled (dk-alchemy-v3 registry, read 2 Nov).
- Compute-node is a D029 fleet host in `dk-alchemy-v3/registry/hosts.yaml` with `*-compute-node` VM rows in four cluster files;
  `common/runbooks/compute-node-bringup.md` is the evacuation and LiteLLM procedure.

## Workstreams

### W1. F1 — `dkify intent` is the entry point and refuses what is over appetite (P1)

- **Problem:** 64 intents across the repos, 30 without frontmatter, 44 with zero workstreams; 001's 7,600-word brief
  became 173 tasks and 62 waves. Nothing stops the next one.
- **Do:** in `packages/py/dkify`, add `dkify intent create [--from <issue|file|finding>] | check | split | submit`:
  frontmatter per `dk.intent.v1` (new schema in `schemas/`), appetite closed set (`one PR` ≤ 600 words, `one stage`
  ≤ 1,500, `two stages`, `three stages` ≤ 3,000), 1–5 workstreams, ≤ 3 open questions; `check` is exit 1 with the
  first violation; `split` proposes child intents; `submit` sets `status: ready` and, when connected, posts the
  event. `/dk-auto` refuses an unchecked intent. Follows dkify's conventions (stdlib, `register(sub)`, `emit`,
  startup budget, unit + acceptance tests).
- **Don't:** add a GitHub trigger (F3); make the template a catalog item (parked); touch `/dk-specify` beyond the
  refusal.
- **Done when:** `dkify intent check .dk/intents/001-governed-coding-delivery-monorepo.md` exits 1 naming the
  appetite overrun, and on `002-platform-baseline.md` exits 0; `dkify --version` still under 60 ms; dkify's suite
  green.
- **Risk:** low: new command, no behaviour changed elsewhere.

### W2. F1 — the replay gate is under ten minutes and identical to local (P1)

- **Problem:** CI median 10.2 min, green ≈ 25; every PR paid twice; the gate list differed between local and CI.
- **Do:** cache keys from `tools/scripts/checkset.mjs` (gate list + toolchain locks + dkify tree hash) for Turbo
  and uv; `turbo run --affected` and `changed_only` gates; `swarm` pushes once per wave and keeps the PR draft until
  `stage close`; the `proof` jobs gated on their inputs (lockfiles, Dockerfiles, `install.sh`); `test:docker:build`
  and `DKIFY_TOKEN` off the PR path (already) and the Runner image build off the merge queue unless its inputs
  changed.
- **Don't:** delete `checkset.mjs`; loosen a gate to make it faster; run the docker suites per push again.
- **Done when:** ten consecutive PRs on this branch's successors have a replay median ≤ 6 min and the same verdict
  as the recorded local attempt (`dk.task-attempt.v1` gate list equals the replay's); first-pass green ≥ 90% over
  those ten.
- **Risk:** medium: cache correctness; a wrong key is a false green.

### W3. F2 — publish a verdict and promote `shared-staging` (P1)

- **Problem:** a green merge is proof to nobody; alchemy's updater has never run.
- **Do:** `publish.yml` on `push: main` after `proof`: build `os-api` to GHCR by digest; write `verdict-<sha>`
  (`dkav3.verdict.v1`: result, mode, runs, tree, `checkset` hash, image digests) as an Actions artifact; add
  `.dk/app.toml` (`dkav3.app.v1` v1.1.0); put both schemas in `schemas/`. In dk-alchemy-v3: tenant row `dk` with
  `target: shared`, enrol `shared` only, `APP_UPDATER_WIRED` on for staging, the 30-minute updater reads the verdict
  and moves `shared-staging`; the soak evaluator records the first 24-hour window without acting; one prd pin move is
  the only production step and is a person's.
- **Don't:** deploy from CI (GITOP); the 37-gate cut or `dk.yml` rewrite (parked); a second tenant; publish the
  retiring Runner image.
- **Done when:** `gh run download -n verdict-<sha>` on a merge commit yields a verdict that validates and whose
  digests `docker buildx imagetools inspect` resolves; Argo shows `shared-staging` Healthy and Synced on those digests
  within 30 minutes of the merge; `soak/shared/<sha>.yaml` exists after 24 hours.
- **Risk:** high: first live promotion through GitOps; alchemy's updater code path has never executed.

## Constraints

- Green is `[gates]` in `.dk/config.toml` (`pnpm run lint`, `typecheck`, `test`, the Python skeleton tests,
  `dkify check`), locally and in `replay` identically; CI may replay, never define.
- Nothing secret is committed; provider keys exist only in Doppler and LiteLLM's env; model calls go through LiteLLM
  on Compute-node.
- dkify changes follow `packages/py/dkify/AGENTS.md` (stdlib + lazy PyYAML, startup < 60 ms, `register(sub)`,
  `emit`, exit codes, tests for every behaviour).
- Images and actions pinned (PINIMG, PINACT); infra through GitOps only; append-only records (IMMUT).
- The plan and the spec bind; where this intent disagrees with the spec, the spec wins and this file is corrected.

## Out of scope

- The factory's behaviour (F3) and the 001 Runner's retirement; the dkify public split and the catalog becoming
  the runtime source (F4); plugins, harnesses, dkify Desktop, os-app, os-mcp (006–008).
- Graduation to production beyond the single person-made pin move; drills; the alchemy gate cut.
- Everything in `common/parked-items.md`.

## Known answers

- Sandbox for F3 → Docker on Compute-node; the factory's Postgres → CNPG on `shared` (plan decisions table).
- Unit of work → a stage; the checkpoint → `stage-status.md`.
- Where model calls go → LiteLLM on Compute-node, lanes `dk-fast|dk-mid|dk-premium|dk-judge`
  (`D-20261102-litellm-for-everything`).
- Who approves production → a person; F2 moves the prd pin once, by hand, as its last step.
- Is the 001 Runner extended meanwhile → no.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Approve the alchemy PRs: Compute-node out of the fleet; `dk` tenant row and `shared` enrolment; `APP_UPDATER_WIRED` | Operator | runbook step 3; W3 |
| Set Doppler `dk/compute-node` and the GHCR publish token for `publish.yml` | Operator | runbook step 5; W3 |
| Spend: budgets on person keys and the first paid runs through LiteLLM | Operator | runbook step 6 |
| The one production pin move after the first clean soak | Operator | end of W3 |

## Verification

- End to end: a `one PR` intent (`003-*`) passes `intent check`, is planned by `/dk-auto`, its PR replays green in
  ≤ 6 minutes with the same gate list as the local attempt, merges through the queue, publishes `verdict-<sha>`, and
  `shared-staging` is Healthy and Synced on its digests within 30 minutes. Operator signs off on the staging observation
  and the soak record; everything before it is machine-checked.

## Open questions

1. Does `publish` run for every green `main` commit or only for commits that close a stage? Cost vs. granularity.
   Default: every green `main` commit; the verdict records the stage, if any.
2. Is the first promoted workload os-api alone, or os-api plus a placeholder factory image? Default: os-api alone.
3. Does the alchemy change (tenant row, updater wiring) land as PRs in dk-alchemy-v3 or does the reduced alchemy move
   into `apps/alchemy/` first? It decides where F2's second half is reviewed. Default: PRs in dk-alchemy-v3; the move
   is 004.
