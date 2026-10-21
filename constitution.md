# Data Kinetic Central Constitution (`constitution.md` · `dk.constitution.v1`)

**Scope:** Central Machine & Fleet Constitution (`~/.dk/constitution.md` ↔ Repo `.dk/memory/constitution.md` ↔ `DK-OS Policy Engine`)  
**Version:** `2026.10.1` (`dkify v3.9.0` Pre-Launch Baseline)  
**Status:** Active Central Local File — Evolved via `dkify` Run Telemetry & `DK-OS` Impact Scoring

---

## 1. Purpose & How This Constitution Evolves

This `constitution.md` is the **single, evolving source of engineering law** across `dkify`, `dk-harnesses`, `dk-os`, and every repository managed by `dkify`.

Unlike static style guides or per-repo `.dk/memory/principles.md` files that drift and rot over time:
1. **Every Constitutional Principle Maps to a Consolidated Dictionary Tag (`[TAG_ID]`) and a Bundled Fixture Test (`control/` + `violation/`):** A principle without a mechanical check is merely advice; if it matters, it has a tag in `tags.toml` verified by `dkify tag check --root`.
2. **Every Principle Carries a Measured Impact Score (`0–100`):** Computed continuously from `.dk/runs/tasks.jsonl`, `events.jsonl`, `~/.dk/feedback/*.json`, and `DK-OS` `run_records` across four dimensions:
   - **Prevention Rate (40%):** Violations caught in `<80ms` by `pre-tool` / `post-tool` hooks before a red `task verify` attempt.
   - **Jev Blind-Spot Elimination (25%):** Reduction in `jev.flagged_but_gates_green` semantic failures after the rule was introduced.
   - **First-Pass & Token Lift (20%):** Improvement in first-pass verification rate and reduction in wasted retry tokens (`dk.run.v3`).
   - **Signal-to-Noise Ratio (15%):** Inverse of `# dk:allow <TAG>` exemptions and agent friction reports (`dkfp*`).
3. **Zero Legacy Drag:** Deprecated concepts, superseded schemas, and retired shims are aggressively purged at each minor release boundary rather than carried forward as permanent compatibility debt.

---

## 2. Core Constitutional Principles & Impact Scorecard

| ID | Principle | Enforced Tag / Gate | Stack Scope | Impact Score | Empirical Evidence (Last 7 Days · `v3.7`–`v3.8.1`) |
|---|---|---|---|---:|---|
| **C-01** | **Plan & Scope Before Code:** Every multi-step change requires a plan (`plan.md`) and declared file touches in `tasks.md`. Undeclared file writes are blocked before touching disk. | `hook pre-tool` (`plan-gate`, `sh_writes`) + `scope` gate | `all` | **97 / 100** | Blocked 100% of out-of-scope shell/tool writes in `<20ms` p95 across 6 active repos; eliminated cross-worker merge collisions in `/dk-swarm`. |
| **C-02** | **Self-Cleaning Memory Hygiene:** Agent memory (`context.md ≤ 150`, `blockers.md ≤ 200`, `lessons.md ≤ 200`) must stay within strict line budgets, contain zero resolved blockers, zero duplicate headings, and zero dangling file paths. | **`[MEMHY]`** (`max_lines`, `unique`, `paths_exist`, `grep`) | `all` | **95 / 100** | Keeps prompt cache hit rates `>90%` (`dk.run.v3`) and eliminates mid-task context compactions (`rereads_after = 0`). Proven in `674-memory-hygiene`. |
| **C-03** | **Zero Secrets or Credentials in Code, Logs, or Telemetry:** No API keys, bearer tokens, or private keys may enter tracked files, logger calls, run bundles, or feedback drafts. | **`[NOLOG]`** + **`[SECRT]`** + `gates.redact()` | `all` | **99 / 100** | 0 credential leaks across 45 local incident captures and all `dk.run.sync.v3` payloads (`redact.ts` redaction count verified in DB). |
| **C-04** | **Fail-Closed Verification & Bounded Rollback:** A task is done only when every configured gate (`test`, `lint`, `typecheck`, `tag`, `harness`, `plugin`) exits `0` on the actual committed tree. Red attempts roll back cleanly to `pre_sha` while preserving `refs/dkify/attempts/<run>/<task>`. | `dkify task verify` + `dkify check` | `all` | **96 / 100** | Exposed 2 critical fail-open gaps in `v3.8.1` (`#721`/`#722` harness nested status & `#731` refused core skill sync) now mandated for `v3.9.0` fix. |
| **C-05** | **Bounded Subprocess & Gate Resource Fairness:** Every child process runs in its own session with a watchdog; shared machine gate slots (`DK_GATE_WORKERS`) use bounded per-gate worker caps (`workers = 1` for serial linters/docs, `workers = 4` for parallel test suites) and re-entrant bypass for nested `verify` tests. | `proc.py` + `budget.py` + **`[NSHLL]`** | `all` | **93 / 100** | Directly prevents the 600s gate-budget starvation (`#734`) and nested-verify self-deadlock (`#730`) observed in `dk-alchemy-v3`. |
| **C-06** | **Sub-80ms Hook Budget & Quiet Self-Observation:** Agent hooks (`pre-tool`, `post-tool`, `brief`, `stop`) must finish in `<80ms` of `dkify` CPU time. Internal `hook_slow` telemetry must never trigger recursive agent nudges. | `hooks.py` (`BUDGET_MS = 80`) + `nudge.py` filter | `all` | **91 / 100** | `hook stop` breached 80ms 194× (`#715`) and triggered false nudge loops (`#723`, `3b960b503519dd6f`); moving stop-hook file scans to tail-index resolves both. |
| **C-07** | **Idempotent Mutations & Store-Verified Receipts:** Every state-mutating API or sync operation requires an idempotency key and verifies the underlying store before reporting `stored: true`. | **`[IDMPT]`** + **`[IMMUT]`** | `api` / `dk-os` | **94 / 100** | Prevented silent run-record loss in `dk-os` (`012-run-records` L033: "check the store, not the receipt"). |
| **C-08** | **Strict Boundary Schema & Type Validation:** All external inputs, config layers (`.dk/config.toml`), and CLI contracts (`dk.app-harness-cli.v1`) fail closed on unknown keys, wrong types, or invalid enums. | **`[TYPED]`** + **`[ZVAL]`** + `config.wrong_values()` | `python` / `ts` | **90 / 100** | Eliminated silent string-to-bool config bugs (`commit_renders = "false"`) in `v3.8.0`. |
| **C-09** | **Conflict-Free Parallelism (Branch-Safe IDs & Worktrees):** Parallel branches and swarm worktrees must never collide on sequential counters (`D###`, `L###`, `NNN` feature numbers) or shared mutable state. | `graph.py` + Date/Slug Decision & Lesson IDs (`#704`, `#706`) | `all` | **89 / 100** | Eliminates the `D014–D019` merge conflicts and feature `003` number collisions seen in `rocksteady` (`#704`, `#705`, `#706`). |
| **C-10** | **Aggressive Version Hygiene (No Legacy Drag):** When a subsystem or schema is superseded (e.g., `2.x` `dk.*` skills, `3.0` `.dk/manifest.json` / `sqlite` / `goose` / `mesh`, `3.6` in-core `jev`), remove the dead shims from core and provide a 1-command `dkify clean --legacy` purge. | `CORE_LINES <= 10500` + `dkify clean --legacy` | `dkify` / `dk-os` | **92 / 100** | Removes ~600 lines of `3.0` `adopt.py` / `legacy-renders.json` baggage and fixes `#733` (false-positive `.dk/manifest.json` collision in `dk-alchemy-v3`). |

---

## 3. Active Constitutional Recommendations Queue (Generated from Last 7 Days of Runs)

The following high-impact recommendations were synthesized from the **25 open local incidents (`~/.dk/feedback/*.json`)** and **GitHub Issues `#704`–`#734`** collected between `2026-10-11` and `2026-10-18`:

### Recommendation R-01 (Impact Score: 96 — Immediate Adopt for `v3.9.0`)
- **Finding:** `dkify` task verification and `jev` plugins evaluated dirty workspace files (`.cursor/`, `.archify/`, `.dk/plugins/jev/jev.jsonl`) that were either pre-existing before `task begin` or written by a plugin gate itself (`#714`, `#728`, `#729`).
- **Constitutional Rule Addition (C-04.1 — Task Delta Isolation):**
  > *"Task verification and plugin judges (`jev`) MUST evaluate only the delta between `snapshot.json` (`pre_sha` + pre-existing dirty blob hashes) and the current tree, and MUST ignore `.dk/plugins/**` runtime logs just as `.dk/runs/**` is ignored."*
- **Enforced By:** `taskrun.py` delta filter + `NEVER_WALK_PREFIX = (".dk/runs/", ".dk/telemetry/", ".dk/plugins/")`.

### Recommendation R-02 (Impact Score: 94 — Immediate Adopt for `v3.9.0`)
- **Finding:** Shared machine gate budget (`budget.py`) defaults `workers = None` to *all* machine slots (`9/9`), starving 1-worker gates for 600s (`#734`) and deadlocking outer `pytest` gates that spawn nested `dkify task verify` calls (`#730`).
- **Constitutional Rule Addition (C-05.1 — Bounded Default Workers & Re-Entrant Budget):**
  > *"Built-in lint/typecheck/docs presets MUST request `workers = 1`; parallel test presets request `workers = min(4, half_cores)`. Any child process carrying `DK_GATE_SLOT_HELD=1` inherits its parent's slot grant instead of re-acquiring from the machine pool."*
- **Enforced By:** `budget.py` re-entrancy check + `gates.py` preset defaults.

### Recommendation R-03 (Impact Score: 91 — Immediate Adopt for `v3.9.0`)
- **Finding:** Stop-hook nudges (`nudge.py`) repeatedly told agents to `git stash apply` swarm pre-flight stashes that `swarm merge` had already restored (`#723`, `e730ccd9e538ccb8`), and flagged `dkify`'s own `hook_slow` events as "unexplained incidents to investigate" (`3b960b503519dd6f`).
- **Constitutional Rule Addition (C-06.1 — Nudge Truthfulness):**
  > *"A nudge packet MUST exclude stashes belonging to runs where `stash_restored == true` (or not present in `git stash list`) and MUST exclude `event == 'incident'` rows of kind `hook_slow`."*
- **Enforced By:** `nudge.py` packet builder + `swarm.py` stash ledger.

### Recommendation R-04 (Impact Score: 88 — Adopt in Coordinated `dkify` + `dk-os` Buildout)
- **Finding:** Parallel feature branches collide when appending sequential `D###` numbers to `.dk/memory/decisions.md` or `L###` to `.dk/memory/lessons.md` (`#706`), and when creating features on branches not named `NNN-slug` (`#704`).
- **Constitutional Rule Addition (C-09.1 — Collision-Free Memory & Feature IDs):**
  > *"New decisions and lessons may use date-slug IDs (`D-YYYYMMDD-slug`, `L-YYYYMMDD-slug`) or per-file entries merged into the index, and `taken_numbers()` MUST scan `.dk/specs/*` across all remote refs (`refs/remotes/origin/*`), not only branch names matching `NNN-`."*

---

## 4. How `dkify` & `DK-OS` Manage `constitution.md`

1. **Local Central Copy (`~/.dk/constitution.md`) & Repo Copy (`.dk/memory/constitution.md`):**
   - `dkify setup` installs the packaged `constitution.md` to `~/.dk/constitution.md`.
   - `dkify init` and `dkify sync` link/merge the active constitutional principles and their Consolidated Tag Dictionary rules (`tags.toml`) into the project, replacing ad-hoc per-run tag invention.
2. **CLI Commands (`dkify constitution`):**
   - `dkify constitution show [--scores]` — Displays the active principles, their mapped `[TAG_ID]` checks, and their local/fleet Impact Scores.
   - `dkify constitution recommend` — Analyzes `.dk/runs/` (`gate_failures`, `jev.flagged_but_gates_green`, `escalations`, and `~/.dk/feedback/`) and proposes specific constitutional principles or Tag Dictionary rules with their expected impact score.
   - `dkify constitution apply <ID>` — Enables the principle and its pre-tested `[TAG_ID]` from the Consolidated Tag Dictionary in `.dk/config.toml` and verifies its `control/` + `violation/` fixtures via `dkify tag check --root`.
3. **DK-OS Fleet Evolution (`GET/POST /v1/constitution`):**
   - Connected orgs and opted-in community users feed anonymized tag/gate catch rates and Jev disagreement reductions to DK-OS.
   - DK-OS recalculates global and per-stack **Impact Scores** weekly and pushes updated recommendations and Tag Dictionary packs back to `~/.dk/constitution.md`.
