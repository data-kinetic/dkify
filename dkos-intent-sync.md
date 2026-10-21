# `dk-os` & `dkify-ops` Intent Sync Brief: Capturing Run Repair, Transparent Usage, Local Self-Heal & Tag Consolidation

**Target Repository:** `/Users/nick/Code/dk-os` (`apps/api`, `packages/contracts-dkify`, `packages/dkos-runtime`, `python/dkify-ops`)  
**Source Repository:** `/Users/nick/Code/dkify-v3` (`v3.8.1` + `origin/674-memory-hygiene` → `v3.9.0`)  
**Visual Reference:** [`.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-producthunt.png`](./.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-producthunt.png)

**Confirmed Alignment & New Capabilities (2026-10-18):**
1. **Live Status UI Benchmark & Baseline Feed (`GET /v1/benchmarks/baseline`):** Powers the comparison bars in `dkify dashboard` (First-Pass Verified Rate, Model Lane Latency/Cost, and Prompt Cache Efficiency vs. Community/Org Baselines).
2. **Community Email Registration & Opt-In Anonymized Telemetry ("Give-to-Get" Exchange):** Captures adopter identity (`email`) via a frictionless registration endpoint (`POST /v1/community/register`) even before full enterprise `dkify connect`, and rewards opt-in anonymized telemetry (`dk.run.v3`, `dkfp*`, `dk-sig-*`) with live benchmark baselines, self-heal recipes, and Tag Dictionary updates.
3. **Validated Local Self-Heal & Cloud Escalation Loop (`POST /v1/heals` & `POST /v1/run-issues`):** Accepts **locally validated self-heal patches** (`dk.heal.patch.v1` — changes proven green by `dkify task verify` locally) so DK-OS learns from successful local repairs, while escalating unhealed local failures (`dk-sig-*`) to E2B `HostedAttemptService` workers.
4. **Central Tag Dictionary & Auto-Generated Fixture Test Registry (`GET/POST /v1/tags/dictionary`):** Consolidates tags across runs and orgs so users never have to write regex rules or tag tests from scratch; every canonical tag in DK-OS carries its `enforce` rules plus its `control/` and `violation/` fixture test suite (`dkify tag check --root`).

---

## 1. Executive Summary: The 7 Capabilities `dk-os` Must Enable

When developers adopt `dkify`, we want two things to happen simultaneously:
1. **For the developer:** `dkify` feels complete, visual (`dkify dashboard --serve --open`), self-healing (`dkify heal`), and zero-friction on tags (pre-built Tag Dictionary + tests).
2. **For Data Kinetic (`DK-OS`):** We know who is using `dkify` (at least their email address), we receive opt-in anonymized telemetry + validated local self-heal fixes, and every run compounds DK-OS's proprietary dataset of model benchmarks, repair recipes, and consolidated tag rules.

Here is the complete map of the **7 Capabilities** in `dk-os` and `dkify-ops`:

| # | Capability in `dk-os` + `dkify-ops` | Endpoint / Module in `/Users/nick/Code/dk-os` | What It Captures from `dkify` | What Value It Delivers Back to User & Data Kinetic |
|---|---|---|---|---|
| **1** | **Email Identity & Opt-In Anonymized Telemetry ("Give-to-Get")** | `POST /v1/community/register`<br>`POST /v1/community/telemetry` | User `email`, `dkify_version`, stack, and (when opted-in) anonymized `dk.run.v3`, `dkfp*`, and `dk-sig-*` summaries. | Gives Data Kinetic a complete adopter lead funnel; unlocks **Community Benchmark Baselines**, **Self-Heal Recipes**, and **Tag Dictionary updates** in the user's local Status UI. |
| **2** | **Zero-Touch Session-End Usage Projection & Sync** | `dkify_ops/inbox.py` (`ON_SESSION_END`) + `POST /v1/run-sync` (`run-sync.service.ts`) | `.dk/runs/tasks.jsonl` + session transcripts projected to `dk.run.v3` (5 token buckets + `compactions[].rereads_after`). | Eliminates manual `run_usage export` pipes; guarantees 100% of connected sessions populate `run_records` automatically. |
| **3** | **Validated Local Self-Heal Ingestion & Recipe Distribution** | `POST /v1/heals`<br>`GET /v1/heals/recipes` | `dk.heal.patch.v1`: When `dkify heal` fixes a `dk-sig-*` or `dkfp*` locally and proves all gates pass (`dkify task verify` = `0`), sends the anonymized root-cause signature + validated fix pattern to DK-OS. | DK-OS builds a verified library of self-heal recipes (`~/.dk/ops/heal-recipes.json`); the next time any user hits `dk-sig-*`, `dkify heal` applies the proven fix immediately. |
| **4** | **Run Issue Escalation & E2B Cloud Repair** | `POST /v1/run-issues` (`run-issues.service.ts`) → `HostedAttemptService` | `.dk/runs/<run_id>/` failure bundle (`invocation.json`, `snapshot.json`, `diff-at-failure.patch`, `gates/*.log`, `dk-sig-<16hex>`) when local self-heal cannot resolve a failure. | Deduplicates failures across the org, links to Plane (`work-items`), and spawns a bounded E2B cloud worker to repair the branch and return a verified PR. |
| **5** | **Fleet Tool-Incident & Friction Loop** | `POST /v1/incidents` + `fixed_in` feed in `/v1/capabilities` | `~/.dk/feedback/<fp>.json` (`dk.dkify-incident.v1`: `exception`, `hook_error`, `hook_slow >80ms`, agent `friction`). | Real-time reliability radar for `dkify` across OS/Python/agent versions; stamps `fixed_in` back into `~/.dk/feedback/<fp>.json` so `dkify doctor` and the Status UI alert users when a fix ships. |
| **6** | **Live Status UI Benchmarks & Transparent Usage Ledger** | `GET /v1/benchmarks/baseline`<br>`GET /v1/runs/usage-summary`<br>`dkify ops usage` | Aggregated `run_records` across models (`haiku-4.5`, `sonnet-4.5`, `opus-4.5`, `gpt-5-codex`), stacks, and harnesses. | Feeds `~/.dk/ops/benchmarks.json` so the local `dkify dashboard` Status UI renders real-time comparison bars (First-Pass Rate, Median Latency, Cost/Task, Cache Hit Ratio vs. Baseline). |
| **7** | **Consolidated Tag Dictionary & Fixture Test Service** | `GET /v1/tags/dictionary`<br>`POST /v1/tags/propose` | Custom tags written in repos + `jev.flagged_but_gates_green` blind spots across `run_records`. | Consolidates ad-hoc per-run tags into canonical, versioned **Tag Dictionary Packs** (`tags.toml`) complete with auto-generated `control/` and `violation/` fixture tests (`dkify tag check --root`). |

---

## 2. Detailed Specification of the New Capabilities in `dk-os`

### Capability 1: Community Email Registration & Opt-In Anonymized Telemetry ("Give-to-Get")

#### Why This Solves the OSS Adoption Blind Spot
If 10,000 developers install `dkify` from Product Hunt or Hacker News, we cannot wait until they buy an enterprise DK-OS seat to know who they are or to learn from their runs. At the same time, forcing mandatory telemetry without consent destroys developer goodwill.

#### How It Works
1. **Frictionless Email Handshake (`POST /v1/community/register` in `apps/api/src/auth/` or `clients/`):**
   - Accepts `{ email: string, git_name?: string, stack?: string, agents?: string[], telemetry_opt_in: boolean }`.
   - Issues a lightweight, non-org-bound community token (`dkc_<random>`) stored in `~/.dk/identity.json` (and triggers a welcome magic-link / verification email).
   - Even if the user sets `telemetry_opt_in = false`, Data Kinetic captures the **verified developer email, stack (`python`/`node`/`rust`/`go`), and configured agents (`claude`/`codex`/`omp`)** so we have full visibility into who is using `dkify`.
2. **The Value Exchange for Anonymized Telemetry (`POST /v1/community/telemetry`):**
   - We make a transparent, compelling case in the CLI (`dkify init` / `dkify register`) and in the Status UI header:
     > *"Opt into anonymized run & heal telemetry (`dk.run.v3` metrics + `dk-sig-*` signatures — never source code or prompts) to unlock Live Community Model Benchmarks, Instant Self-Heal Recipes, and Consolidated Tag Dictionary updates in your local Status UI."*
   - When `telemetry_opt_in = true`:
     - Every `session-end` sends an **anonymized digest** (workspace/repo names hashed with a local salt, all secrets stripped via `redact.ts`, containing only: `dkify_version`, `stack`, `lane`, `model`, `outcome`, `duration_ms`, 5 token bucket counts, `compactions` count & `rereads_after`, failed gate category, `dkfp*` tool incidents, and `dk-sig-*` / `dk.heal.patch.v1` metadata) to `POST /v1/community/telemetry`.
     - The response payload returns the latest **`benchmarks.json`**, **`heal-recipes.json`**, and **`tags-dictionary.toml`** straight to `~/.dk/ops/`, which `dkify dashboard` immediately renders!

---

### Capability 3: Validated Local Self-Heal Loop (`dkify heal` ↔ `POST /v1/heals` in `dk-os`)

#### Why Local Validation Before Upstream Sync Is Critical
As you noted: *"We should also allow the dkify self-heal feature, which means that if it finds issues, it makes the changes locally so that we have validated changes to go back. Ensure DK-OS can handle this type of stuff so we can do it."*

Unvalidated AI "auto-fixes" are dangerous noise. By requiring `dkify` to **make the repair locally inside an isolated worktree and pass `dkify task verify` (and/or `dkify tag check --root`) before recording it as a self-heal**, every self-heal event sent to DK-OS is **mathematically proven to turn a red gate green**.

#### End-to-End Local Self-Heal → DK-OS Flow
```
[Local Run Fails Gate or Tag Check]
       │
       ├──► 1. `runlog.py` captures `.dk/runs/<run_id>/`:
       │       • `snapshot.json` (`pre_sha`) + `diff-at-failure.patch`
       │       • `gates/<name>.log` + deterministic signature `dk-sig-<16hex>`
       │       • Rolls back main working tree cleanly
       │
       ├──► 2. `dkify heal <run_id>` (or auto-heal on Attempt #1 failure):
       │       • Checks `~/.dk/ops/heal-recipes.json` for a known recipe matching `dk-sig-<16hex>`
       │       • Spawns isolated worktree `.dk/runs/<run_id>/heal-wt` at `pre_sha + diff-at-failure.patch`
       │       • Applies repair (recipe or targeted repair agent prompt with gate log + fix guidance)
       │       • Runs `dkify task verify` (and `dkify tag check`) inside `heal-wt`
       │
       ├──► 3A. IF GREEN (Validated Local Fix!):
       │       • Fast-forwards / commits validated change to user's branch
       │       • Records `dk.heal.patch.v1` in `.dk/runs/<run_id>/heal.json`:
       │         `{ signature: "dk-sig-...", failed_gate, error_norm, fix_kind, fix_diff_redacted, verified_gates, duration_ms }`
       │       • Syncs `dk.heal.patch.v1` to DK-OS `POST /v1/heals`
       │       • DK-OS indexes the proven fix under `dk-sig-<16hex>` for fleet reuse!
       │
       └──► 3B. IF STILL RED (Cannot Heal Locally):
               • Leaves user's working tree clean (rolled back)
               • Offers 1-command escalation to DK-OS E2B Cloud Repair:
                 `dkify ops issue-sync <run_id> --repair` (`POST /v1/run-issues`)
```

#### What `dk-os` Enables to Handle `dk.heal.patch.v1` (`apps/api/src/runs/heals.service.ts`)
1. **Schema (`@repo/contracts-dkify`):** `dk.heal.patch.v1`
   - `schema`: `"dk.heal.patch.v1"`
   - `signature`: `"dk-sig-<16hex>"` or `"dkfp<16hex>"`
   - `category`: `"tag_violation" | "test_failure" | "typecheck_failure" | "lint_failure" | "harness_failure" | "dkify_incident"`
   - `failed_gate`: string (`"tag:MEMHY"`, `"pytest"`, `"mypy"`, etc.)
   - `normalised_error`: string (redacted)
   - `remediation_summary`: string (redacted 1-line explanation of what changed)
   - `patch_ast_pattern` / `redacted_patch`: string (only included when allowed by privacy mode; stripped of secrets by `redact.ts`)
   - `validation_proof`: `{ exit_code: 0, gates_passed: string[], duration_ms: number, dkify_version: string }`
2. **DK-OS Heal Recipe Promotion (`GET /v1/heals/recipes`):**
   - When DK-OS sees `N >= 3` validated local self-heals for the same `dk-sig-<16hex>` (for example, a common `pnpm -s` script trap, a `MEMHY` archive pointer fix, or a FastAPI test fixture reset), DK-OS promotes that pattern into a signed **Heal Recipe** distributed to all connected/registered `dkify` clients.

---

### Capability 6: Supporting the Local Status UI (`GET /v1/benchmarks/baseline` + `dk.dashboard.v1` Extensions)

To make the local Status UI (`dkify dashboard --serve --open`) display rich model benchmarks, assumptions, versions, and self-heal cards (as rendered in `status-ui-producthunt.png`), `dkify` and `dk-os` coordinate via two clean JSON files:

1. **Local Data Enrichments in `build_dashboard_data()` (`src/dkify/report.py`):**
   - `versions`: `{ dkify_version, dkify_sha, python_version, stack, harness_id, harness_verified, dkos_connected, dkos_email, telemetry_mode }`
   - `assumptions`: parsed from `.dk/specs/<feature>/spec.md` (`## Assumptions` / `## Clarifications`) and `.dk/memory/decisions.md`, matched against completed tasks/tags.
   - `models`: per-lane and per-model breakdown (`lane`, `model_id`, `attempts`, `first_pass_rate`, `median_ms`, `tokens_prompt`, `tokens_cache_read`, `est_cost_usd`).
   - `heals`: list of recent `.dk/runs/<run_id>/heal.json` records showing `signature`, `task`, `failed_gate`, `status: "self_healed_verified"`, and `dkos_synced`.
   - `tag_dictionary`: summary of active tags from `tags.py:load()`, their source (`dictionary` vs `org` vs `custom`), and their fixture test status (`control_pass`, `violation_pass`).
2. **Remote Benchmark Baseline from `dk-os` (`GET /v1/benchmarks/baseline` → `~/.dk/ops/benchmarks.json`):**
   - `dk-os` queries `run_records` (`apps/api/src/runs/run-records.service.ts`) grouped by `(stack, lane, model)` over a rolling 30-day window and publishes:
     ```json
     {
       "schema": "dk.benchmarks.v1",
       "generated_at": "2026-10-18T12:00:00Z",
       "cohort": "python-uv",
       "baseline": {
         "first_pass_rate": 0.74,
         "cache_hit_rate": 0.68,
         "compactions_per_task": 0.42,
         "lanes": {
           "fast": { "median_ms": 24000, "first_pass_rate": 0.81, "cost_usd": 0.05 },
           "mid":  { "median_ms": 48000, "first_pass_rate": 0.72, "cost_usd": 0.24 }
         }
       }
     }
     ```
   - `dkify dashboard` reads `~/.dk/ops/benchmarks.json` if present (or falls back to the repo's own historical 30-day rolling average when 100% offline) to render the **Comparison Benchmark Bars** (`This Run 88.9% vs. Baseline 74.0%`).

---

### Capability 7: Consolidated Tag Dictionary & Pre-Built Tag Test Registry (`apps/api/src/policy/tags-dictionary.service.ts`)

#### Why Tag Consolidation Belongs in `dk-os` + Packaged `tags.toml`
When agents run `/dk-constitution` across 50 different repositories without a dictionary, they invent 50 slightly different versions of `[tags.NOLOG]`, `[tags.NO_CONSOLE]`, `[tags.TYPED]`, etc., and force the developer to debug broken regexes during `dkify task verify`.

By moving to a **Consolidated Tag Dictionary with Bundled Fixture Tests**:
1. **Standardized Dictionary (`tags.toml` + `GET /v1/tags/dictionary`):**
   - Every tag has a single canonical ID (`MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT`, `RBAC`, `SEGMN`), a version (`v1.2`), a stack selector (`all`, `python`, `node`, `go`, `rust`), declarative `enforce` rules, and a clear `fix` instruction.
2. **Bundled Fixture Tests (`control/` and `violation/`):**
   - Using `origin/674-memory-hygiene`'s `dkify tag check --root DIR` feature, every dictionary tag includes a small, self-contained `control/` file set (guaranteed to `PASS`) and `violation/` file set (guaranteed to `FAIL` on every rule in `enforce`).
   - **Zero User Test Burden:** Users never write tests for dictionary tags; `dkify` and CI verify the dictionary against its bundled fixtures automatically.
3. **DK-OS Tag Consolidation Loop (`POST /v1/tags/propose`):**
   - When a connected repo *does* define a custom tag in `.dk/config.toml` (or when DK-OS's Improvement Engine spots a recurring `jev.flagged_but_gates_green` pattern), DK-OS:
     1. Clusters similar custom tags across repos (e.g., merging 6 variations of "no raw SQL outside repository layer"),
     2. Synthesizes a clean declarative `enforce` rule (`grep` / `max_lines` / `unique` / `paths_exist`),
     3. Automatically generates and verifies the `control/` and `violation/` fixture test files in an E2B sandbox via `dkify tag check --root`,
     4. Publishes the consolidated tag to the Org / Community Tag Dictionary (`GET /v1/tags/dictionary`), so every repo can enable it with `dkify tag add <ID>` (or inherit it automatically via signed org config `dkify ops config`)!

---

### Capability 8: Central Constitution Impact Engine & Recommendations (`apps/api/src/policy/constitution.service.ts`)

To power the centralized [`constitution.md`](./constitution.md) across local machines (`~/.dk/constitution.md`) and connected repositories (`.dk/memory/constitution.md`), `dk-os` adds a **Constitution Impact & Recommendation Engine**:

1. **Empirical Impact Scoring (`0–100`) per Principle & Tag (`GET /v1/constitution`):**
   - Aggregates `run_records` (`dk.run.v3`) and incident telemetry (`dkfp*`) across the org and opted-in community fleet to compute a real-time **Impact Score** for every constitutional principle (`C-01`..`C-10`) and Consolidated Dictionary Tag (`[MEMHY]`, `[NOLOG]`, `[SECRT]`, `[IDMPT]`, etc.):
     - `prevention_score` (40%): Hook & local gate catches prior to commit.
     - `jev_alignment_score` (25%): Reduction in `jev.flagged_but_gates_green` semantic escapes when the principle is active.
     - `efficiency_lift_score` (20%): Improvement in `first_pass_rate` and reduction in retry tokens/compactions.
     - `precision_score` (15%): `1 - (allow_overrides + friction_incidents) / total_checks`.
2. **Contextual Recommendations (`GET /v1/constitution/recommendations?stack=python`):**
   - Given a repo's stack, recent `gate_failures` histogram, and Jev findings, returns ranked constitutional upgrades (e.g., *"Enable Principle `C-05.1` + Tag `[NSHLL]` — Impact Score 94 on Python repos; prevents subprocess hangs and gate slot starvation"*).
3. **Aggressive Legacy Purge Alignment in `dk-os` & `dkify-ops`:**
   - Remove any residual `dkify 3.0` (`dk.run.v1`/`v2`, `.dk/manifest.json`, `.dk/config.yaml`, `mesh-queue`) parsing paths in `dkify-ops` and `contracts-dkify`; enforce strict `v3` (`dk.run.v3`, `dk.constitution.v1`, `dk.heal.patch.v1`) schemas only.

---

## 3. Coordinated Spec Buildout Plan (`dkify` ↔ `dk-os`)

To align both repositories for pre-prelaunch testing, we structure the work as a **2-Repo Coordinated Spec Pair** tracked by a single master GitHub Coordination Issue:

| Spec Track | Repository | Feature Spec Path | Scope & Deliverables |
|---|---|---|---|
| **Track A (`dkify v3.9.0`)** | `data-kinetic/dkify` | `.dk/specs/001-v39-prelaunch-consolidation/` | **Stage 1:** Merge `674-memory-hygiene` + Aggressive Legacy Cleanup (retire `adopt.py`/`legacy-renders.json` from core, fix `#733`, add `dkify clean --legacy`).<br>**Stage 2:** Fix all 25 open 7-day run feedback incidents (`#713`–`#734` + 3 `sunday-drive` incidents + `#704`–`#706`, `#708`).<br>**Stage 3:** Central `constitution.md` (`dkify constitution`), Consolidated Tag Dictionary (`tags.toml` + `tag-tests/`), Live Status UI (`dashboard.html`), and native `run_usage` (`#615`).<br>**Stage 4:** Validated Local Self-Heal (`dkify heal`) worktree runner. |
| **Track B (`dk-os 018`)** | `data-kinetic/dk-os` | `.dk/specs/018-prelaunch-telemetry-and-constitution/` | **Stage 1:** Auto-sync `dk.run.v3` on `ON_SESSION_END` in `python/dkify-ops` + remove any 3.0 legacy shims.<br>**Stage 2:** Community Email Registration & "Give-to-Get" Anonymized Telemetry (`POST /v1/community/register`, `POST /v1/community/telemetry`, `GET /v1/benchmarks/baseline`).<br>**Stage 3:** Central Constitution & Consolidated Tag Dictionary APIs (`GET /v1/constitution`, `GET /v1/tags/dictionary`, `POST /v1/tags/propose`).<br>**Stage 4:** Validated Local Heal & Tool Incident Ingestion (`POST /v1/heals`, `POST /v1/incidents` returning `fixed_in`). |

