# `dkify` Open-Source & Servicing Intent Brief (`v3.8.1` + `674-memory-hygiene` → Public OSS Launch `v3.9.0`)

**Repository:** `/Users/nick/Code/dkify-v3`  
**Baseline Evaluated:** `main` (`v3.8.1`, commit `fe2cf0a`) + Most Advanced Branch `origin/674-memory-hygiene` (commit `421f731`, +12 commits ahead of `main`)  
**Status — Decisions Locked & Extended (2026-10-18):**
- **Release Baseline:** Merge `origin/674-memory-hygiene` into `main` and launch as **`v3.9.0`**.
- **Extension 1 — Live Local Status UI (`dkify dashboard --serve --open`):** Upgrade `templates/dashboard.html` + `report.py:build_dashboard_data()` into an engineer-friendly, live-polling mission control UI showing active stage/wave execution, assumptions (`spec.md` / `decisions.md`), versions (`dkify`, harness, agent, model), model lane performance vs. baseline benchmarks, local self-heal events, and the consolidated tag dictionary. Doubles as our **#1 Product Hunt gallery hero image**.
- **Extension 2 — Email Registration + Opt-In Anonymized Telemetry Value Exchange:** Add lightweight community registration (`dkify register <email>` or prompt on first dashboard/connect run) so we know who is adopting `dkify`, paired with a clear **Give-to-Get Value Exchange** for opt-in anonymized telemetry (users who opt into anonymized `dk.run.v3` / `dkfp*` / `dk-sig-*` sync receive live community benchmark baselines, `fixed_in` auto-heal rules, and upgraded Tag Dictionary packs back from DK-OS).
- **Extension 3 — Local Validated Self-Heal (`dkify heal`):** When `dkify` encounters a tool incident (`dkfp*`) or a failed task verification (`dk-sig-*`), allow `dkify` to apply & validate the fix locally in an isolated worktree (`dkify task verify` / `pytest` must pass) so only **validated, green fixes** are committed locally or sent upstream to DK-OS.
- **Extension 4 — Consolidated Tag Dictionary & Pre-Built Fixture Test Suite (`tags.toml` + `tests/fixtures/tags/`):** Stop pushing tag regex/rule authoring and tag test creation onto the user every run. Ship a **Consolidated Tag Dictionary** (`MEMHY`, `NOLOG`, `SECRT`, `IDMPT`, `TYPED`, `ZVAL`, `RBAC`, `IMMUT`) backed by pre-built `control/` and `violation/` fixture test suites verified via `dkify tag check --root`, and synced/updated from DK-OS.

**Companion Documents:**
- [`dkos-intent-sync.md`](./dkos-intent-sync.md) — What must be enabled in `dk-os` and `dkify-ops` to power the Status UI benchmarks, email/opt-in anonymized telemetry exchange, validated self-heal loop, and Tag Dictionary distribution.
- [`strategic-proposition.md`](./strategic-proposition.md) — Competitor analysis, unique value proposition, Product Hunt / Show HN launch playbook (featuring the new Status UI hero asset), and 30/60/90-day roadmap.  
**Visual Artifacts:**
- **Live Status UI Hero Mockup (HTML + 2x Retina PNG for Product Hunt):** [`.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-preview.html`](./.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-preview.html) | [`.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-producthunt.png`](./.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-producthunt.png)
- **End-to-End Architecture Diagram:** [`.archify/workflow-dkify-end-to-end-flow-20261018-060234/diagram.html`](./.archify/workflow-dkify-end-to-end-flow-20261018-060234/diagram.html)

---

## 1. Executive Thesis: A Complete, Self-Healing Local Engine Linked to DK-OS

> *"Most of the baseline spec-and-task scaffolding will run to zero pretty soon; our durable advantage is above that — in the harnesses, the deterministic verification loop, the consolidated tag dictionary, and the DK-OS control plane."*

A full audit of `/Users/nick/Code/dkify-v3` (`main` at `v3.8.1` + `origin/674-memory-hygiene` at `421f731`) confirms that `dkify` already contains the core runtime primitives—and already stays 805 lines under its `10,500` `CORE_LINES` budget (`9,695` lines).

To make the local CLI feel **complete, visually magnetic on Product Hunt, self-healing, and frictionless on tags**—while capturing high-signal adoption and improvement data in **DK-OS**—we anchor the launch on **five pillars**:

1. **Zero-Bloat Telemetry & Forensics Already Built In (`feedback.py`, `runlog.py`, `report.py`, `scripts/run_usage`):** `dkify` already captures tool incidents (`dkfp<16hex>`), task failure bundles (`dk-sig-<16hex>`), 5-bucket token & compaction usage (`dk.run.v3`), and Jev-vs-gates matrices (`dk.review.v1`).
2. **An Engineer-Grade Live Local Status UI (`dkify dashboard --serve --open`):** Transforms the existing `src/dkify/share/templates/dashboard.html` (`dk.dashboard.v1`) into a dark, high-contrast, live-updating observability cockpit that developers can watch alongside their terminal—and that serves as our **Product Hunt #1 gallery hero visual**.
3. **Email Registration + Opt-In Anonymized Telemetry ("Give-to-Get" Flywheel):** Captures who is adopting `dkify` via a lightweight email handshake (`~/.dk/identity.json` → DK-OS community registry) without forcing code telemetry. Users who opt into anonymized telemetry (`dk.run.v3` + `dkfp*` + `dk-sig-*`) automatically receive **live model benchmark baselines, auto-heal recipes, and updated Tag Dictionary packs** back from DK-OS.
4. **Validated Local Self-Heal (`dkify heal`):** When `dkify` hits a failure (`dk-sig-*`) or tool incident (`dkfp*`), it doesn't just dump a log—it spins up an isolated repair attempt against the captured `pre_sha` + `diff-at-failure.patch`, validates the fix against the full gate suite (`dkify task verify`), applies the green fix locally, and offers the validated patch upstream to DK-OS.
5. **Consolidated Tag Dictionary & Pre-Built Tag Tests (`tags.toml` + `--root` Fixtures):** Eliminates the #1 source of per-run user friction. Instead of making users invent regexes and tests for tags every run, `dkify` ships (and syncs from DK-OS) a **Consolidated Tag Dictionary** where every tag (`MEMHY`, `NOLOG`, `SECRT`, `IDMPT`, `TYPED`, `ZVAL`, `RBAC`, `IMMUT`) comes pre-packaged with its enforcement rules AND its `control/` + `violation/` fixture test suite (`dkify tag check --root`).

---

## 2. Review of the Repo & Most Advanced Branch (`origin/674-memory-hygiene`)

### 2.1 Current State of `main` (`v3.8.1`, commit `fe2cf0a`)
- **31 stdlib-only Python modules** in `src/dkify/` (`9,634` non-blank lines vs. `10,500` budget in `tests/unit/test_principles.py`).
- **16 slash skills** rendered natively across **Claude Code (`claude`)**, **OpenAI Codex (`codex`)**, and **Oh My Pi (`omp`)**.
- **Sub-80ms Hook Enforcement:** `dkify hook pre-tool` AST-lexes shell commands (`sh_writes`), blocks unauthorized file writes (`exit 2`), and enforces principle tags (`dkify hook post-tool`) on every edit.
- **Built-in Local Dashboard Server (`src/dkify/report.py:891`):** `dkify dashboard --serve [--port 8765] [--open]` already runs a zero-dependency `ThreadingHTTPServer` bound to `127.0.0.1` that rebuilds `/dashboard/data.json` (`dk.dashboard.v1`) on every 5-second poll!

### 2.2 What `origin/674-memory-hygiene` (`421f731`) Already Unlocked for Our Tag Dictionary
Inspecting `origin/674-memory-hygiene` (+12 commits ahead of `main`) reveals that **it already built the exact foundation needed for the Consolidated Tag Dictionary and Tag Test system**:
- **`src/dkify/tags.py:catalog()` (line 436):** Reads `src/dkify/share/data/tags.toml` so `dkify tag list` displays shipped dictionary tags as `available` and `dkify tag add <ID>` copies them into `.dk/config.toml` with zero user flag authoring:
  > *`"Tags dkify ships ready to add, from the packaged data only: what tag add copies is what this version tested."`*
- **`dkify tag check --root DIR` (line 510):** Runs the active tags against an arbitrary fixture directory (`tests/fixtures/memory-hygiene/control` must exit `0`; `tests/fixtures/memory-hygiene/violation` must exit `1`), proving the tag's rules work without touching the user's source tree!
- **3 New Declarative Check Kinds (`max_lines`, `unique`, `paths_exist`) + Per-Rule `scope`:** Powers `[tags.MEMHY]` and makes declarative multi-rule tags possible without custom bash scripts.

---

## 3. Deep Dive on the 4 New Extensions to the Intent

### 3.1 Extension 1: The Live Local Status UI (`dkify dashboard --serve --open`)

![dkify Live Status UI — Product Hunt Hero Preview](/Users/nick/Code/dkify-v3/.archify/workflow-dkify-end-to-end-flow-20261018-060234/status-ui-producthunt.png)

#### Why We Need It
Pure CLI output scrolls off the terminal during a 10-task `/dk-swarm` or `/dk-build`. Developers want a **live visual cockpit** they can keep open beside their terminal or IDE to see *where it's at, what it's doing, what assumptions it made, which models are running, how they compare to a benchmark baseline, and what issues were self-healed*. Furthermore, this exact screen gives us **arresting, high-signal engineer eye-candy for Product Hunt and GitHub**.

#### What Already Exists vs. What We Upgrade in `dk.dashboard.v1`
`src/dkify/report.py` (`build_dashboard_data`, `write_dashboard`, `serve_dashboard`) and `src/dkify/share/templates/dashboard.html` already serve a self-contained, zero-network HTML/SVG page polling `/dashboard/data.json` every 5 seconds.
By enriching `build_dashboard_data()` (which explicitly documents `"Additive only: add keys, never rename or remove them"`) and upgrading `templates/dashboard.html` to the layout in `status-ui-preview.html`, the live UI displays **8 high-signal panels**:

1. **Header & Identity Bar:**
   - Project & active feature/branch + pulsing live state badge (`SWARM WAVE 2 ACTIVE` / `VERIFYING T009`).
   - Version pills: `dkify v3.9.0 (<sha>)`, `harness: dk.app-harness.v1 ✓`, `tags: 12/12 dictionary ✓`, Hook p95 latency (`14ms / <80ms budget`), and **DK-OS Connection & Identity status** (`connected · email · anon-sync ON`).
2. **"Where It's At" — Active Execution Panel:**
   - Current stage (`Stage 1 of 1`), active task (`T009`), assigned lane & model (`mid: claude-sonnet-4.5`), real-time gate progress (`pytest ✓ · ruff ✓ · mypy ✓ · tag:MEMHY ✓`), and the exact command line running.
3. **Conflict-Free DAG Wave Topology (`dkify graph waves`):**
   - Visual wave rows showing every task chip color-coded by live state (`landed`, `verifying`, `self-healed #1→#2`, `waiting`, `failed`) with duration and lane badges, proving zero file-touch overlap across parallel git worktrees.
4. **Model Lanes & Benchmark Comparison Bar:**
   - Per-lane breakdown (`fast`, `mid`, `premium`, `judge`) showing exact model version (`claude-haiku-4.5`, `claude-sonnet-4.5`, `opus-4.5`, `gpt-5-codex`), **1st-pass verified rate**, **median duration**, and **cost/tokens per task**.
   - **Comparison Benchmark Bars:** Compares this run's **First-Pass Verified Rate** (`88.9%`) and **Prompt Cache Efficiency** (`91.4% cache_read`) against the **DK-OS Community / Org Baseline** (`74.0%`), giving users immediate visual proof of how their setup performs.
5. **Assumptions & Constitutional Decisions Panel:**
   - Extracts recorded assumptions from `.dk/specs/<feature>/spec.md` (`## Assumptions` / `/dk-clarify` & `/dk-auto` checkpoints) and architectural decisions from `.dk/memory/decisions.md` (`D-###`), linking each assumption to the task or tag that verified it.
6. **Verification Matrix (`Jev vs. Gates`) & Context Compaction Health:**
   - 2×2 agreement matrix (`Jev PASS/FAIL` × `Gates Green/Red`), highlighting any blind spots (`⚑`), plus live **Context Compaction & Reread Tax** (`0 compactions · 0 rereads`) and **Hook Guard** stats.
7. **Issues & Validated Local Self-Heal Panel:**
   - Displays any gate failure (`dk-sig-<16hex>`) or tool incident (`dkfp<16hex>`), the automatic rollback ref (`refs/dkify/attempts/...`), the local repair diff applied, the green re-verification result (`Attempt #1 → #2 PASS`), and its anonymized sync status to DK-OS.
8. **Consolidated Tag Dictionary & Fixture Health Panel:**
   - Shows active tags from the consolidated dictionary (`[MEMHY]`, `[NOLOG]`, `[SECRT]`, `[IDMPT]`), their declarative check kinds, and their planted fixture verification status (`control ✓ · violation ✓`).

---

### 3.2 Extension 2: Email Identity + Opt-In Anonymized Telemetry ("Give-to-Get" Flywheel)

#### The Goal
We want to know **who is adopting `dkify`** (at minimum an email address) and encourage users to send **anonymized telemetry and self-heal outcomes back to DK-OS**—without ever violating developer trust or forcing raw code uploads.

#### How the Two-Tier Opt-In Works
1. **Lightweight Email Registration (`~/.dk/identity.json` → `POST /v1/community/register` in DK-OS):**
   - When a user runs `dkify init`, `dkify dashboard --open`, or `dkify connect` for the first time, `dkify` prompts (or accepts `--email you@domain.com` / reads `git config user.email` with confirmation):
     > *"Enter your email to unlock the live DK-OS Model Benchmark Baseline & Consolidated Tag Dictionary updates (telemetry remains opt-in): [nick@company.com]"*
   - Stores `{ "email": "...", "community_token": "dkc_...", "telemetry_opt_in": "anonymized" | "off" }` in `~/.dk/identity.json` (outside the repo, `0600` permissions).
2. **The "Give-to-Get" Anonymized Telemetry Exchange (`[telemetry] mode = "anonymized"`):**
   - Users do **not** have to send telemetry to use `dkify`. However, both the CLI and the Status UI make the value proposition explicit:
     - **What you send when `anonymized` is ON:** Secret-redacted, path-hashed run metrics (`dk.run.v3` 5-bucket token ratios, model lane success rates, gate failure counts, `dk-sig-*` signatures, `dkfp*` tool incident fingerprints, and validated self-heal rule diffs). **Never source code, never file contents, never customer prompts.**
     - **What DK-OS sends back to your local `dkify` in return:**
       1. **Live Model & Stack Benchmark Baselines** (`~/.dk/ops/benchmarks.json`) rendered directly in your local Status UI (so you can see how `sonnet-4.5` vs `gpt-5-codex` is performing on your stack across the community).
       2. **Instant `fixed_in` & Self-Heal Recipes** for any `dkfp*` or `dk-sig-*` signature your machine hits.
       3. **Updated Consolidated Tag Dictionary Packs** distilled from fleet-wide Jev findings.

---

### 3.3 Extension 3: Validated Local Self-Heal (`dkify heal`)

#### The Problem
Today, when `dkify task verify` fails (`gate_failed`) or `dkify` hits a configuration/tag/harness issue, `runlog.py` rolls back the working tree and saves the failure bundle in `.dk/runs/<run_id>/` (`diff-at-failure.patch`, `gates/<name>.log`, `refs/dkify/attempts/<run_id>/<task>`), and `dk-debug` instructs an agent how to debug it manually.

#### How `dkify heal` Closes the Loop Locally & With DK-OS
We introduce a first-class **Validated Local Self-Heal workflow** (`dkify heal [<run_id> | <fp>] [--apply]`):
1. **Trigger:** Runs automatically on a red verification attempt when `[heal] mode = "auto"` (or on demand via `dkify heal <run_id>`).
2. **Isolated Worktree Sandbox:**
   - Creates a temporary git worktree at `.dk/runs/<run_id>/heal-worktree` checked out at `snapshot.json`'s `pre_sha` with `diff-at-failure.patch` (or the attempt ref `refs/dkify/attempts/<run_id>/<task>`) applied.
3. **Diagnosis & Repair Synthesis:**
   - Reads the deterministic signature (`dk-sig-<16hex>` or `dkfp<16hex>`), the failing gate log tail (`gates/<name>.log`), and queries the local/DK-OS Known-Fix recipe cache (`~/.dk/ops/heal-recipes.json`) or dispatches a bounded repair turn to the configured agent with the exact gate output.
4. **Strict Local Validation Gate (Never Unverified Changes):**
   - Runs the full `dkify task verify` gate suite (and `dkify tag check --root` if a tag or memory file was repaired) inside the heal worktree.
   - **If RED:** Discards the heal worktree; nothing in the user's checkout is touched, and the bundle is flagged for DK-OS Cloud Repair (`dkify ops issue-sync --repair`).
   - **If GREEN (Validated):** Applies the verified commit/patch to the active branch, records `outcome = "healed"` with `healed_from_run_id` in `.dk/runs/tasks.jsonl`, displays the purple `SELF-HEALED LOCALLY → VERIFIED ✓` badge in the Status UI, and packages the **validated fix delta** (`dk.heal.patch.v1`) so the user (or `dkify-ops`) can send the proven resolution back to DK-OS!

---

### 3.4 Extension 4: Consolidated Tag Dictionary & Pre-Built Tag Tests (`tags.toml` + Fixture Suites)

#### The Problem You Identified
> *"Finally, tags are unique each run. I do wonder if we should handle a system that consolidates all the tags, we have a tagging dictionary, but also tagging tests, and so we don't have to push that on the user every time to handle it."*

Right now in `/dk-constitution` (`src/dkify/share/commands/dk-constitution.md:33`), the prompt asks the agent/user to invent `[tags.<ID>]` TOML tables and regexes per repo from scratch. That causes three problems:
1. **Tag Drift Across Runs/Repos:** One run invents `[tags.NO_SECRETS]`, another invents `[tags.NOLOG]`, another writes a broken regex that false-positives or silently matches nothing.
2. **Untested Tag Rules:** Users don't have time to write a positive (`control/`) and negative (`violation/`) test fixture for every tag they add.
3. **Lost Fleet Learning:** When DK-OS discovers a great new tag rule (e.g., from a Jev disagreement), it needs a standard dictionary ID to push it to every repo.

#### The Solution: The Consolidated Tag Dictionary & Bundled Fixture Tests
Building directly on `origin/674-memory-hygiene`'s `src/dkify/share/data/tags.toml` and `dkify tag check --root DIR`:

1. **Ship a Canonical, Versioned Tag Dictionary in `src/dkify/share/data/tags.toml` (Synced with DK-OS):**
   Instead of only shipping `MEMHY`, `tags.toml` becomes the **Consolidated Tag Dictionary** organized by stack/domain packs, with standardized canonical IDs across all `dkify` and `DK-OS` repos:

   | Canonical Tag ID | Category / Pack | Declarative Check Kinds Included | What It Enforces Out of the Box |
   |---|---|---|---|
   | **`[MEMHY]`** | `core` (All repos) | `max_lines`, `unique`, `paths_exist`, `grep` | Memory/context files stay within line budgets, no resolved blockers left behind, no duplicate headings, no dangling file paths. |
   | **`[NOLOG]`** | `security` (All repos) | `grep` (`absent`) | No tokens, secrets, passwords, or raw auth headers passed to logger calls. |
   | **`[SECRT]`** | `security` (All repos) | `grep` (`absent`) | No hardcoded API keys (`sk-`, `ghp_`, `AKIA`, `dkos_`, `PRIVATE KEY`) in tracked source files. |
   | **`[NSHLL]`** | `security` (Python/Node) | `grep` (`absent`) | No `shell=True` or unescaped `child_process.exec` in application code. |
   | **`[TYPED]`** | `quality` (Python/TS) | `grep` + `command` (scoped) | No unannotated public functions or raw `any` without `# dk:allow TYPED <reason>`. |
   | **`[ZVAL]`** | `api` (Backend) | `grep` (`present`) | Every controller/route boundary validates input against a schema before service execution. |
   | **`[IDMPT]`** | `api` (Backend) | `grep` / `command` | State-mutating endpoints/handlers enforce idempotency keys or conflict clauses. |
   | **`[IMMUT]`** | `data` (Audit/Ledger) | `grep` (`absent`) | Append-only ledger/record tables never run `UPDATE` or `DELETE` in application services. |

2. **Bundled Tag Test Suites (`src/dkify/share/data/tag-tests/<TAG_ID>/{control,violation}/`):**
   - Every tag in the Consolidated Tag Dictionary ships with its own **pre-built `control/` (must exit `0`) and `violation/` (must exit `1`) mini-fixture trees**—just like `tests/fixtures/memory-hygiene/{control,violation}` in `674-memory-hygiene`!
   - A single command—`dkify tag verify-dictionary` (or `dkify tag check --self-test`)—automatically runs `dkify tag check --root` against both `control/` and `violation/` for every active dictionary tag in `<50ms`.
   - **Result:** The user never has to write a regex or write a tag test. During `dkify init` or `/dk-constitution`, `dkify` auto-activates the recommended dictionary pack for the detected stack (`core + security + python/node`), and `dkify sync` keeps the dictionary updated from DK-OS!
   - If a repo ever invents a custom local tag, DK-OS's **Tag Consolidation Service** (detailed in [`dkos-intent-sync.md`](./dkos-intent-sync.md)) normalizes, deduplicates, auto-generates its `control/` + `violation/` fixture test, and promotes proven tags into the org/global dictionary.

---

## 4. 7-Day Run Feedback Backlog Audit (`v3.7`–`v3.8.1`, Oct 11–18, 2026)

Since enabling the automated feedback loop in `v3.7` (`#552`), **45 unique incident fingerprints** have been captured in `~/.dk/feedback/*.json` across 8 active repositories (`dkify-v3`, `dk-os`, `dk-alchemy-v3`, `silver-ground-truth`, `rocksteady`, `mega-surgeo`, `kitman-labs-workshop`, `sunday-drive`).
- **20 incidents** (`#667`–`#684`) were fixed in `v3.7.x`–`v3.8.1`.
- **25 local incidents remain `open`** (`22` filed on GitHub as `#713`–`#734` on `2026-10-18`, plus **3 brand-new unfiled incidents** from `sunday-drive` on `2026-10-18`), alongside **8 structural workflow issues** (`#704`–`#711`, `#615`, `#547`).

Every single one is accounted for below and assigned to its pre-prelaunch wave:

### Cluster A — Fail-Open Verification Holes in `dkify check` (P0 Must-Fix for `v3.9.0`)
| Issue / Fingerprint | Repo Observed | Root Cause in `src/dkify/` | Exact Fix |
|---|---|---|---|
| **`#731`** (`02f529cbacb45db8`) | `dk-alchemy-v3` | `dkify sync --check` logs `refused=[".agents/skills/dk-plan/SKILL.md"], changed=0` when a `dkify`-owned skill was hand-edited, **and exits `0`** because `scaffold._sync` only returns `1` when `changed > 0`, ignoring `refused`. | Return `1` in `scaffold._sync(check=True)` whenever `changed > 0 or refused` so `dkify check` fails closed on tampered core skills. |
| **`#721` & `#722`** (`8f1fbe74725347d6`, `354f14092e385521`) | `dk-alchemy-v3` | `dkify harness verify` exits `1` when a native harness CLI probe fails (`status == "FAIL"`), but `dkify check` (`check.leg_harness`) passes `harness.verify` results through severity-only `_failed()`, exiting `0` (`PASS`)! | Align `check.leg_harness` with `cmd_harness_verify` so any nested `status == "FAIL"` fails `dkify check`. |

### Cluster B — Shared Gate Budget Starvation & Nested-Verify Deadlock (P0 Must-Fix for `v3.9.0`)
| Issue / Fingerprint | Repo Observed | Root Cause in `src/dkify/` | Exact Fix |
|---|---|---|---|
| **`#734`** (`8079dfd34891d578`) | `dk-alchemy-v3` + `silver-ground-truth` | Gates with `workers = None` default to reserving **all** machine slots (`budget = 9`). A 1-worker docs gate starved for `600s` (`env_failed/gate_budget`) while `silver-ground-truth` repeatedly grabbed all 9 slots without FIFO ordering. | Set explicit default `workers = 1` on serial presets (`lint`, `typecheck`, `docs`) and `workers = min(4, budget)` on parallel test presets; add FIFO waiter ticket ordering in `budget.py`. |
| **`#730`** (`cdb10e1cbaf28a46`) | `dk-alchemy-v3` | An outer `pytest` gate holds all machine budget slots (`workers = None`) and runs an acceptance test that spawns a nested `dkify task verify`, which deadlocks waiting for slots held by its own parent process! | Export `DK_GATE_SLOT_PID=<pid>` when holding a budget grant; nested `budget.acquire()` in a descendant process reuses the parent grant instead of deadlocking. |
| **`#720`** (`83ac6185bc14e39b`) | `silver-ground-truth` | `task verify T064` hung for 19 min after `pytest` printed `892 passed in 335.65s` because a leaked background child held stdout/stderr pipes open. | Close/drain child pipes promptly when the session leader exits in `proc.run()`. |

### Cluster C — Stop-Hook Latency (`×194`) & Nudge Hallucination Loops (P0 Must-Fix for `v3.9.0`)
| Issue / Fingerprint | Repo Observed | Root Cause in `src/dkify/` | Exact Fix |
|---|---|---|---|
| **`#715` & `#716`** (`c5637e8f799c7627` `×194`, `26bd24267252f335` `×3`) | `dk-os`, `sunday-drive`, `mega-surgeo`, `kitman`, `silver-ground-truth` | `hook stop` (`135–163ms`) and `hook plan-gate` (`104ms`) exceed the `80ms` hook budget when scanning large `.dk/runs/events.jsonl` and `tasks.jsonl` files from start to end on every turn. | Read only the tail (`seek(max(0, size - 65536))`) of `events.jsonl` / `tasks.jsonl` in `nudge.py` and `hooks.py`. |
| **`#723` & UNFILED `e730ccd9e538ccb8`** | `mega-surgeo`, `sunday-drive` | Stop-hook nudge repeatedly tells the lead agent to `git stash apply` swarm pre-flight stashes (`80c1bb687020`, `4dd6d4f2f880`) **after** `swarm merge` already restored them (`stash_restored: true`), risking overwriting live `memory/build.json`. | In `nudge.py`, cross-check `swarm.json` (`stash_restored == true`) and `git stash list` before emitting a stash-restore nudge. |
| **`#723` & UNFILED `3b960b503519dd6f`** | `mega-surgeo`, `sunday-drive` | Stop-hook nudge tells the agent to investigate "unexplained bare `incident` events" in `events.jsonl`, which are `dkify`'s own `hook_slow` telemetry records (`c5637e8f799c7627`). | Exclude `kind == "hook_slow"` (and internal `dkfp*` tool telemetry) from agent-facing incident nudges in `nudge.py`. |

### Cluster D — `task verify` Delta Isolation, Rollback & Plugin Logs (P0 Must-Fix for `v3.9.0`)
| Issue / Fingerprint | Repo Observed | Root Cause in `src/dkify/` | Exact Fix |
|---|---|---|---|
| **`#729`** (`a786245e176fb39b`) | `dk-alchemy-v3` | First `task verify` runs `jev` plugin, which writes `.dk/plugins/jev/jev.jsonl`; retry `task verify` treats `jev.jsonl` as dirty task work and tries to commit it. | Add `.dk/plugins/` (`*.jsonl` / runtime logs) to `NEVER_WALK_PREFIX` in `taskrun.py` alongside `.dk/runs/` and `.dk/telemetry/`. |
| **`#714` & `#728`** (`2559cd10bbc7a870`, `327db37c39129714`) | `dk-alchemy-v3` | `jev` plugin gate inspects all untracked/dirty workspace files (`.cursor/`, `.archify/`, `panache`) instead of only the task delta captured against `snapshot.json`. | Pass the exact task delta file list (`changed_files` vs `snapshot.json`) in the `dk.gate-plugin.v1` stdin payload so `jev` judges only task changes. |
| **`#726`** (`95f510565d45e8b1`) | `dkify-v3` (`T044`) | After a red gate on a task that staged (`git add`) a newly created file, rollback runs `git rm --cached` without `-f` and fails with `staged content different from both the file and the HEAD`. | Pass `-f` to `git rm --cached -f --ignore-unmatch` during `taskrun.py` rollback. |

### Cluster E — Swarm Merge, Stage Ledger, Graph & Preset Friction (P0 Must-Fix for `v3.9.0`)
| Issue / Fingerprint | Repo Observed | Root Cause in `src/dkify/` | Exact Fix |
|---|---|---|---|
| **`#718` & `#719`** (`45b0437341fbc1f1`, `bc9f318505688a6c`) | `dk-alchemy-v3` | `swarm.py:mirror` copies `.dk/runs/` from lane worktrees and crashes with `shutil.Error: [Errno 13] Permission denied` when pytest scratch dirs inside `.dk/runs/` contain read-only (`0444`) `.git/objects/pack/` files. | Mirror only `dkify` run artifacts (`events.jsonl`, `tasks.jsonl`, `gates/`, `snapshot.json`, `attempt.json`) and skip nested `.git/` or `chmod u+w` before copy. |
| **`#717`** (`5248e998c22a0bd3`) | `dk-alchemy-v3` | `dk-swarm.md` instructs `dkify graph waves --stage`, but `graph.py` CLI parser does not accept `--stage`. | Add `--stage <N>` filter support to `dkify graph waves` (matching `dk-swarm.md`). |
| **`#713` & `#724`** (`5a23eaeafe0fb0d3`, `2e1cf53cc107f6c4`) | `dk-alchemy-v3` | `dkify stage close --pr 16` writes `**PR**: 16` (or overwrites a full PR URL with `16`), breaking ledger checkers that require a full `/pull/16` URL. | If `--pr` is numeric and an existing URL or `origin` GitHub remote exists, format/preserve the full `https://github.com/<org>/<repo>/pull/<N>` URL. |
| **`#727`** (`dbcebf03dd5c6594`) | `mega-surgeo` | Node gate preset runs `pnpm run lint --if-present`; in `pnpm 10.32+`, trailing `--if-present` is passed as an argument to the script (`node: bad option: --if-present`). | Change preset in `gates.py` to `pnpm run --if-present lint` (flag before script name). |
| **UNFILED `28d61bded53488cd`** | `sunday-drive` | `tasks.py` `_NOT_PATH` rejects backticked paths containing spaces (`` `discovery/AI Harness/x.md` ``), causing `graph check` to emit a misleading `TASK-ORPHAN: declares no files`. | Support quoted/backticked relative paths with spaces when they contain `/` and a file extension, or emit an explicit `TASK-PATH-SPACE` diagnostic naming the token. |
| **`#725` & `#732`** (`6ad6f9e4b03512f8`, `1ce6fae83691292d`) | `dk-alchemy-v3` | Cold `DKIFY_HOME` cache skips locked plugins during `dkify sync`; `dk-harnesses` marketplace listed `jev 0.2.3` without tag `jev--v0.2.3`. | Hydrate missing locked plugins during `dkify sync` (or fail closed with clear error) and tag `jev--v0.2.3` in `dk-harnesses`. |

### Cluster F — Multi-Branch Collisions & Structural Spec Evolution (`#704`–`#711`, `#615`, `#547`)
| Issue | Summary | Target Wave |
|---|---|---|
| **`#704` & `#705`** | `feature.taken_numbers()` misses `.dk/specs/NNN-*` on remote branches whose branch name doesn't start with `NNN-`; add `dkify feature rename <old> <new>`. | **Wave 1 (`v3.9.0`)** |
| **`#706`** | Parallel branches adding decisions (`D###`) or lessons (`L###`) collide on sequential numbers and merge-conflict on `decisions.md` / `lessons.md`. | **Wave 1 (`v3.9.0`)** |
| **`#708`** | Require full gates on the merged head after merging `main` into a feature branch (extending `#666` from `swarm merge` to `main` merges). | **Wave 1 (`v3.9.0`)** |
| **`#615`** | Move `scripts/run_usage` (`dk.run.v3` token/cost/compaction capture) into packaged `dkify` / `dkify-ops` so every user gets usage metrics without cloning `dkify-v3`. | **Wave 1 (`v3.9.0`)** |
| **`#709`** | `dkify check --trace`: Mechanical requirement-to-test traceability (`FR-NNN` / `SC-NNN` cited in test files). | **Wave 2 (`v3.9.x`)** |
| **`#710` & `#711`** | Grounding notes (`.dk/ground/<area>.md` with commit-sha staleness checks) & mechanical product model (`dkify model`). | **Wave 2 (`v3.9.x`)** |
| **`#707` & `#547`** | Detached remote gate execution (`[gates] host`) + thin connector seam for `gh` calls. | **Wave 2 (`v3.9.x`)** |

---

## 5. Aggressive Legacy Cleanup Plan ("Zero Legacy Drag into `v3.9.0`")

To stop dragging old `2.x`, `3.0`, and `3.5/3.6` transitional concepts forward into every release:

1. **Retire `src/dkify/adopt.py` (522 lines) + `src/dkify/share/data/legacy-renders.json` (115 lines) from Core (`-637 lines`):**
   - `adopt.py` is 522 lines of archaeology for pre-`2.5.1` (`dk.*` dotted skills) and `3.0.0rc1` (`.dk/manifest.json`, `.dk/config.yaml`, `.dk/tags.yaml`, `.dk/gates.yaml`, `.dk/dkify.sqlite`, `.goosehints`, `dk-conductor`, `dk-mesh`, `dk-plane`).
   - **Why it actively hurts today (`#733` / `dceb89ef86e327dc`):** In `dk-alchemy-v3`, the application uses `.dk/manifest.json` for its own hash manifest. Because `scaffold.py` and `doctor.py` check `(project / ".dk/manifest.json").is_file()`, `dkify` falsely accuses `dk-alchemy-v3` of being a legacy `3.0` install, blocks `dkify sync`, and offers to delete the app's file!
   - **Action:**
     - Remove `adopt.py` and `legacy-renders.json` from `src/dkify/` core (moving them to `scripts/archive/adopt_3x.py` for historical reference only), freeing **522 lines of `CORE_LINES` budget** (currently `10,127 / 10,500`).
     - If any `.dk/manifest.json` check remains in `doctor.py`, require `"dkify_version"` + `"entries"` keys inside the JSON so an app-owned `.dk/manifest.json` (`#733`) is never touched.
2. **Remove Pre-`#546` In-Core Jev Shims (`src/dkify/report.py`, `src/dkify/doctor.py`):**
   - Jev is now a `dk.gate-plugin.v1` connector (`gates.plugins = ["jev"]`). Remove fallback code in `report.py` that still looks for legacy `.dk/runs/jev.jsonl` and top-level `attempt["jev"]` records from `3.5`/`3.6`.
3. **Add `dkify clean --legacy` (and Auto-Purge in `dkify setup`) for `~/.dk/` and `.dk/`:**
   - Even on this machine today, `~/.dk/` still holds dead `3.0` artifacts: `mesh-cache/`, `mesh-queue/`, `namespace.yaml*`, `services/`, `sessions.jsonl`, `dkify-install.json`, `upgrade.log`, `credentials.json`, `data/`, `tools/`.
   - `dkify setup` (with `--purge-legacy` or `dkify clean --legacy`) will cleanly archive/remove dead `3.0` directories from `~/.dk/` and stale `.dk/` artifacts so every machine and repo runs on a pure `v3.9` layout.

---

## 6. Centralized, Evolving `constitution.md` (`dk.constitution.v1`)

We have authored the initial centralized local file at **[`constitution.md`](./constitution.md)**. Here is how it sits in `dkify` and evolves with `DK-OS`:

1. **Three-Tier Resolution (`paths.resolve("constitution.md", project)`):**
   - **Packaged Baseline:** `src/dkify/share/templates/constitution.md` (ships with `dkify`).
   - **Central Machine File:** `~/.dk/constitution.md` (updated by `dkify setup` and `dkify ops sync`).
   - **Repo Layer:** `.dk/memory/constitution.md` (replaces static, un-scored `.dk/memory/principles.md`).
2. **Mechanical Tag Binding + Impact Scoring (`0–100`):**
   - Every principle (`C-01` through `C-10`) links directly to a **Consolidated Tag Dictionary ID** (`[MEMHY]`, `[NOLOG]`, `[SECRT]`, `[NSHLL]`, `[IDMPT]`, `[IMMUT]`, `[TYPED]`, `[ZVAL]`) with bundled `control/` and `violation/` fixture tests.
   - `dkify constitution show --scores` and the **Live Local Status UI** display each principle's **Impact Score**, calculated from:
     - Hook/Gate Prevention Rate (40%)
     - Jev Blind-Spot Reduction (25%)
     - First-Pass & Token Lift (20%)
     - Low Bypass / Friction Ratio (15%)
3. **Recommendation Loop (`dkify constitution recommend`):**
   - Inspects local `.dk/runs/` failures + `DK-OS` fleet advisories (`GET /v1/constitution/recommendations`) and recommends high-impact principles/tags to enable for the repo's stack.

---

## 7. Coordinated Pre-Prelaunch Roadmap (`dkify v3.9.0` ↔ `dk-os 018`)

### Wave 0: Aggressive Legacy Purge & P0 Feedback Backlog Fixes (`dkify`, Days 1–2)
- [ ] **Merge `origin/674-memory-hygiene` (`421f731`)** into `main`.
- [ ] **Aggressive Legacy Cleanup:** Remove `src/dkify/adopt.py` + `legacy-renders.json` from core (`-522 CORE_LINES`), fix `#733` (`.dk/manifest.json` collision), remove legacy `.dk/runs/jev.jsonl` fallbacks, and purge dead `3.0` files from `~/.dk/`.
- [ ] **Land P0 Fixes for All 25 Open Run Incidents (`#713`–`#734` + 3 unfiled `sunday-drive` incidents) + `#704`–`#706`, `#708`:**
  - Fail-closed `check` (`#731` refused sync skills, `#721`/`#722` harness verify status).
  - Gate budget fairness & nested-verify re-entrancy (`#734`, `#730`, `#720`).
  - Sub-80ms tail-indexed `hook stop` & truthful `nudge.py` (`#715`, `#716`, `#723`, `e730ccd9e538ccb8`, `3b960b503519dd6f`).
  - Task delta isolation for `jev` & `.dk/plugins/` exclusion + `-f` rollback (`#714`, `#728`, `#729`, `#726`).
  - Swarm mirror permissions, `graph waves --stage`, `stage close --pr` URL preservation, `pnpm run --if-present lint`, and space-in-path handling (`#718`, `#719`, `#717`, `#713`, `#724`, `#727`, `28d61bded53488cd`).

### Wave 1: Centralized Constitution, Consolidated Tag Dictionary, Status UI & Native Usage Capture (`dkify`, Days 2–4)
- [ ] **Centralized `constitution.md` (`dkify constitution`):** Ship `constitution.md` to `~/.dk/constitution.md`, wire impact scoring from `.dk/runs/`, and add `dkify constitution show|recommend|apply`.
- [ ] **Consolidated Tag Dictionary (`src/dkify/share/data/tags.toml` + `tag-tests/`):** Ship `MEMHY`, `NOLOG`, `SECRT`, `NSHLL`, `TYPED`, `ZVAL`, `IDMPT`, `IMMUT` with bundled `control/` and `violation/` fixture suites.
- [ ] **Live Local Status UI (`src/dkify/share/templates/dashboard.html` + `report.py`):** Ship the upgraded dark engineer cockpit with model benchmarks vs. baseline, active stage/wave progress, assumptions, local self-heal status, and constitution/tag impact scores.
- [ ] **In-Package Usage Capture (`#615`):** Fold `run_usage` (`dk.run.v3` token/cost/cache-hit/compaction extraction) into `dkify` / `dkify-ops` so every install gets full model metrics.

### Wave 2: `dk-os` Feature `018` Alignment & Validated Local Self-Heal (`dk-os` + `dkify`, Days 3–5)
- [ ] **`dk-os` Feature `018-prelaunch-telemetry-and-constitution`:**
  - `POST /v1/community/register` & `POST /v1/community/telemetry` ("Give-to-Get" email registration + anonymized telemetry exchange).
  - `GET /v1/benchmarks/baseline` (rolling 30-day cohort/model benchmarks for Status UI).
  - `GET /v1/constitution` & `GET /v1/tags/dictionary` + `POST /v1/heals` (Constitution impact scores, Consolidated Tag Dictionary sync, and validated local self-heal patch ingestion).
  - `POST /v1/incidents` (`dkfp*` tool incident ingestion + `fixed_in` advisories).
- [ ] **Validated Local Self-Heal (`dkify heal`):** Isolated git worktree repair + full `dkify task verify` validation before applying locally or syncing `dk.heal.patch.v1` to `DK-OS`.
- [ ] **Pre-Prelaunch E2E Burn-In:** Run the coordinated test matrix across `dkify-v3`, `dk-os`, and `dk-alchemy-v3` with zero open P0 incidents.

