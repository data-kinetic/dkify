# Roadmap: from baseline to the first-light pipeline, in intent-sized phases

Reference material, written 2 Nov 2026 when branch `002-platform-baseline` was cut. The binding documents are
`common/plan/hub-target-plan.md` (what and why), `common/spec/technical-specification.md` (what the things are) and
`common/parked-items.md` (what waits). This file breaks the plan's seven features (002–008 in the plan's numbering)
and its first light (F1–F4) into phases small enough to be one intent each: appetite ≤ `three stages`, 1–5
workstreams, ≤ 3 open questions. Intent ids below are reserved in order; `.dk/intents/` holds the file once a phase
starts. When a phase and the plan disagree, the plan wins and this file is corrected.

**Reconciled 2026-11-02** against `common/errata/hub-delivery-reconciliation-2026-11-02.md`: this file is the
reservation record for ids 003–016; `common/plan/hub-target-plan.md` § Successor sequence holds the dependency order,
bounds and observable exits. Rows below were corrected where they named a guessed trigger instead of the signal the
pipeline emits (`006`) and where an exit could be claimed without evidence (`007`). Each "done when" names the signal,
never a trigger name invented in advance.

## How to read a phase

Each row: the intent id and slug it will carry, the plan stage it serves, the appetite, what is true when it is done,
and what it depends on. The "done when" is the number or artefact the pipeline itself produces; nothing is done on a
person's say-so except the production pin move.

## Phase 0: done on branch 002

| Intent | Serves | What landed |
|---|---|---|
| `002-platform-baseline` (branch) | plan 002 (half), 005 (import half) | `common/` as the one home for plan, spec, parked register; dkify imported with history at `packages/py/dkify`; target layout stubbed; CI as `replay` + `proof`; `dkify check` as a local gate; Compute-node runbook; dkify bumped to **3.20.1** as the hub line. |

## Phase 1: the tool that runs the rest (dkify 3.20)

| Intent | Serves | Appetite | Done when | Depends on |
|---|---|---|---|---|
| `003-dkify-320-clean-break` | plan 005 (trim) | two stages | **S1:** the self-upgrade and recovery machinery (`upgrade.py` 2.1k, `upgrade_bootstrap.py`, `gitsrc.py`, `install.py`; ≈ 4k lines) is replaced by `dkify upgrade` = "reinstall from the hub tree or a tag" (`uv tool install` from a path or `git+…@vX`), with the acceptance tests that proved the old path retired with it; `release-image.yml`, `runner-heartbeat.yml` and `containers/dkify` removed (images come from the hub's publish job at F2). **S2:** `marketplace` commands retired in favour of `plugins/` in the hub (the `dk.marketplace.v1` schema stays for the lock); `dashboard`/`watch` kept only if the desktop app will read them, else parked. Startup still < 60 ms; `dkify --version` prints `3.20.1`; every remaining command has a test; CHANGELOG names each removal. Written as `.dk/intents/003-dkify-320-clean-break.md`, which corrects this row: `gitsrc.py` and `install.py` stay (gates, leak, render, stage, plugin, harness and taskrun import them; 2,982 lines go, not ≈ 4k), and whether the container image and its workflows leave now is open there against the plan's "as now". | 002 |
| `004-dkify-intent` | plan 002, first-light F1 | two stages | `dkify intent create [--from issue\|file\|finding] \| check \| split \| submit` exist with `dk.intent.v1` in `schemas/`; appetite closed set (`one PR` ≤ 600 words, `one stage` ≤ 1,500, `two stages`, `three stages` ≤ 3,000), 1–5 workstreams, ≤ 3 open questions; `check` exits 1 naming the first violation on `001-governed-coding-delivery-monorepo.md` and 0 on `002-platform-baseline.md`; `/dk-auto` refuses an unchecked intent. From this phase on, every row below is created with `dkify intent create`. | 003 |
| `005-replay-under-six` | plan 002, F1 | two stages | Turbo and uv caches keyed on `checkset.mjs`'s hash (gate list + toolchain locks + dkify tree); `turbo run --affected` and `changed_only` gates; `swarm` pushes once per wave and keeps the PR draft until `stage close`; `proof` jobs gated on their inputs. Ten consecutive PRs: replay median ≤ 6 min, first-pass green ≥ 90 %, each replay's gate list equal to the recorded local attempt. | 004 |

## Phase 2: merge is promotion (F2)

| Intent | Serves | Appetite | Done when | Depends on |
|---|---|---|---|---|
| `006-publish-verdict` | plan 003 | two stages | The **signal**, not a guessed trigger: `publish.yml` is notified by the completed protected-`main` `ci` push run, verifies the queue run's `proof-receipt` for the same tree and checkset, then publishes `os-api`'s image to GHCR by digest and `verdict-<sha>` in the pinned reader's `dkav3.verdict.v1` field set, with stage and queue linkage in `proof.json`; `.dk/app.toml` (`dkav3.app.v1` v1.1.0) pinned from the released bytes; both contracts in `schemas/`. Done when the pinned reader accepts the artifact by producer run id, every digest resolves, and each planted defect is refused. (Corrected 2026-11-02: a push run carries no `proof` job and the reader refuses a `merge_group` producer.) | 005 |
| `007-alchemy-promotes-staging` | plan 004 (wire only) | three stages | In dk-alchemy-v3 (PRs there; the move to `apps/alchemy` is `013`): Compute-node out of the fleet (runbook step 3); a reviewed tenant row `dk` with a real app policy, `target: shared`, `shared` enrolled; stage-only write scope verified on both the updater matrix and the separate promoter; `APP_UPDATER_WIRED` on for staging; the updater reads the hub verdict and moves `shared-staging`. Argo shows `shared-staging` Healthy and Synced on the verdict's digests **within 30 minutes of the merge**; the soak evaluator writes `soak/shared/<sha>.yaml` after a clean 24 h, bound to the exact infrastructure commit that introduced the staging entry and linked to the app sha, digest and platform pin; a stale or failed soak cannot promote; the prd pin move is a person's approval and a reviewed rollback to a known-good pin is demonstrated. | 006 |

## Phase 3: the factory (F3)

| Intent | Serves | Appetite | Done when | Depends on |
|---|---|---|---|---|
| `008-factory-core` | plan 007 (first half) | three stages | `apps/factory` fills: webhook (two events → `runs` row), worker (`FOR UPDATE SKIP LOCKED`), stations `intake`, `plan`, `execute` on the Docker adapter on Compute-node, per-run LiteLLM key, `runs`/`stages`/`events`/`questions` on `shared`; `redact.py` and the worker env allowlist lifted from `dkos_runner` with adoption records; `tests/test_offline_stage.py` green with `DKIFY_HOME` in a temp dir and no network; `systemd` unit on Compute-node. A `one PR` intent reaches a pushed stage branch. | 007 (for `shared` Postgres), 004 |
| `009-factory-delivery` | plan 007 (second half) | two stages | Stations `judge` (one LiteLLM call per task; prompt lifted), `deliver` (`delivery.py` lifted; draft PR idempotent by run id), `close`, `handoff` (attempt records + cost per station in the PR comment); `attestation.py` lifted; `dk.finding.v1` emitted by every station, `dkify findings list \| reconcile`, bugs → `report issue`, improvements → `kind: improve` intents. `dkify intent submit 0NN-*.md` → draft PR, replay green, judged, costed. | 008 |
| `010-retire-the-runner` | plan 007 (retire) | one stage | After three green factory stages: `apps/dkos-runner`, its CI jobs, the `RAWKEY` tag (its tests move to the factory), the compose `runner` service and the `DKIFY_TOKEN` requirement deleted; `tests/e2e` retargeted at the factory's sandbox; `git grep dkos_runner` empty. | 009 |

## Phase 4: toolkit, catalog, split (F4)

| Intent | Serves | Appetite | Done when | Depends on |
|---|---|---|---|---|
| `011-catalog-is-the-source` | plan 005 (catalog) | two stages | `dkify tag check` and `sync` read `catalog/tags/v3/tags.toml` through `~/.dk/catalog/`; repos say `[tags] catalog = "v3"`, `use = [...]`; custom tags in `.dk/tags/<ID>.toml`; `dkify setup` writes the populated `~/.dk/config.toml`; `tools/machine/setup.sh` makes a machine (points every agent at Compute-node's LiteLLM); the hub's own `[tags.*]` blocks shrink to `use = [...]`. `dkify doctor` lists `manual` checks as unenforced. | 003 |
| `012-public-split` | plan 005 (split) | one stage | `gitleaks` over the combined history once; a split job (git-filter-repo or splitsh) force-pushes `packages/py/dkify` to `data-kinetic/dkify` `main` on every hub merge; `dkify.lock` has one entry; the old repo's branches protected read-only; `install.sh` installs from the mirror or the hub tag. | 011 |

## Phase 5: the vocabulary applied

| Intent | Serves | Appetite | Done when | Depends on |
|---|---|---|---|---|
| `013-alchemy-reduced` | plan 004 (cut) | three stages | 37 gates → 22 infra gates kept, 8 CI-policy gates moved to the hub's proof, 6 dkify duplicates and `proof_reasons` dropped; `dk.yml` ≤ 150 lines; drills T086/T091 wired after the first production pin; the reduced alchemy lives at `apps/alchemy/` or stays in its repo (decision at intent time). Returns from the parked register when its trigger fires (first soak record exists). | 007 |
| `014-plugins-github-plane` | plan 006 | two stages | `plugins/github` (from the factory's delivery code) and `plugins/plane` (from dk-harnesses) pass `tests/conformance`; `dk-core`'s broker, if adopted, under `packages/py/`; `dk.cli-result.v1`, `dk.describe.v1`, `dk.plugin.v1` in `schemas/`; dk-harnesses `plugins/plane` archived. | 011 |
| `015-attention-harness` | plan 007 (attention) | three stages | `harnesses/attention` fresh from daily-triage 002 on the `shared` Postgres: reads factory `waiting` rows, questions, expired proposals, routed findings; `attention-status \| briefing --json \| answer`; rules as `dk.rules.v1`; dkify Desktop reads `briefing --json`. daily-triage PR #8 closed in its favour. | 009, 014 |
| `016-desktop-os-app-os-mcp` | plan 008 | three stages | `apps/desktop` (tray + Swift core from hg@001/002, no Windmill), `apps/os-app` and `apps/os-mcp` from dk-os with `turbo-ignore`; hg, legacy-agent archived; mission-graph's 2.x layout retired; the attached-repo list is `dk`, `dk-alchemy-v3` (until `013` decides), `dkify` (mirror), `mission-graph`. | 015 |

## Future features (parked, with their return triggers)

The authoritative list with status is `common/parked-items.md`. Grouped here by the phase they would attach to:

- **Factory (after `009`):** E2B adapter (second tenant needs isolation or one box saturates); Google AX adapter (AX stable release and E2B cost or isolation a problem); `findings watch` and A/B station variants (ten green stages with cost and first-pass recorded); numeric gates `metric/baseline/must_improve/max_regression` (first `kind: improve` intent with a real metric); `dk-survey` codebase inventory (second repo onboarded or hand catalogue > ~20 rows).
- **Toolkit (after `011`):** per-stack tag variants and planted fixtures (first tag that fires wrongly); gate presets per stack (third repo with the same stack); `dk.agent-target.v1` catalog and Antigravity/Gemini CLI/Cursor/Copilot/OpenCode targets (a fourth agent in daily use); API-driven toolkit refresh (more than three machines or a second operator); `dkify adopt` (F4 done and a beta user asks); intent authoring from other surfaces (desktop or a harness needs to file intents).
- **Alchemy (after `007`):** installation-webhook → tenant-row PR (second external tenant); `registry/targets/` and single-tenant instances (a customer requires single tenancy); drills (first production pin moved).
- **Lines of work (after `015`):** harnesses o2c, r2r, cf, cap, support, outreach, reviews (a paying consumer for the line); plugins gmail, calendar, slack, hubspot, qbo, plaid, posthog, ga, gsearch, zoom, avoma, transcripts, kg (the harness or attention source that needs each); attention voice/TTS/briefing page/Zoom transcripts (desktop app serves `briefing --json`); desktop meeting capture, calendar context, iOS companion (attention briefing in daily use); mission-graph as an enricher (a harness needs the graph).
- **Dropped:** Windmill, OpenHands-server runner, `hg fleet`, `runner.py`, `dkd` distributor (replaced by the factory and its adapters).

## Important details that do not fit a phase

- **An appetite bounds implementation, not waiting.** Code-ready, landed and runtime-observed are three signals. A stage
  may close with a **named external gate** — an observation row with an owner, prerequisites, a due point and an evidence
  location — and the exit stays `runtime-green` until that evidence exists. Nine task rows and five task phases are not
  stages; stages are what `/dk-stage init` writes.
- **Identity is three numbers, one line of work.** An intent, the feature it produces and the plan stage it serves are
  recorded together (intent → feature → plan stage); a number is never reused and a branch name is never the allocator.
  Today: `006-publish-verdict` (intent) → `007-publish-verdict` (feature) → plan stage `003`; roadmap `007`
  (`007-alchemy-promotes-staging`) is a different scope at plan stage `004`.
- **Attribution switches at `008`.** Until the factory makes commits, hub commits follow the session's own trailer; from `008`, `attribution = "dkify"` and the catalog rule (`catalog/attribution.md`) apply, and `dkify task verify` writes the trailer.
- **The three CLI-fidelity guardrails** (stations only call dkify; one attempt record, two readers; the offline stage test as a gate) are tests from `008` on, and `apps/factory/tests/test_contract.py` already enforces the first by reading source.
- **Schema drift to resolve at `006`:** dkify ships `dkav3.app.v1` v1.0.0, alchemy source is v1.1.0 (`role_identifiers`); v1.1.0 wins and lands in `schemas/`.
- **CI numbers on the day** (for the `005` baseline): 58 runs, 11 green, median 10.2 min; first green replay on branch 002 was 12 m 38 s with dkify's suite ≈ 9 min of it.
- **Compute-node leaves the fleet before `007`**, not after: alchemy's `rendered_replicas` gate reads `hosts.yaml`, so the host removal and the `*-compute-node` VM rows go in one PR before the tenant-row PR.
- **Nothing promotes to production by machine** in any phase above. The one prd pin move is a person's, after the first clean soak.

## References

Repositories read for the plan (2 Nov 2026 HEADs): `data-kinetic/dk` (`c45080a`), `data-kinetic/dkify` (`f53c08c`, 648 commits, now `packages/py/dkify`), `data-kinetic/dk-os` (1,757 commits), `data-kinetic/dk-harnesses` (795), `data-kinetic/dk-alchemy-v3` (1,570), `data-kinetic/dkify-runner` (156), `data-kinetic-research/mission-graph` (82), `data-kinetic-research/hg` (11 on main; the work is on five unmerged branches), `example-org/legacy-agent` (38; byte-identical to hg@001), `no-hype-ai/daily-triage` (4 on main; PR #8 holds the attention queue).

Documents in this directory:

- `reference/coding-workflow-audit-2026-11-02.md`: the audit that started this (routines rebuilt per repo, the objective-driven loop, six consolidation phases). Its Phases 1–2 (`dk-survey`, `kind: improve`, numeric gates) are parked items; Phases 3–6 are absorbed by the intents above.
- `reference/monorepo-strategy-2026-10-26.md`: the 26 Oct monorepo strategy, superseded by the plan; its artifacts/releases/secrets block and its "what transfers from the big shops" section were kept into the plan.

Decisions: `.dk/memory/decisions.md` `D-20261102-platform-baseline`, `D-20261102-litellm-for-everything`, and the twelve first-light decisions plus ten open-question resolutions in the plan.
