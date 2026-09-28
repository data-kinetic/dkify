# Plan — bring dkify back to a lightweight harness

*2026-09-28 · main @ 278cdc29 (3.0.0rc4) · status: **proposal, awaiting owner approval** · nothing built yet*

Audit evidence (five independent audits, read-only, scratch projects with `HOME` redirected):
`scratchpad/audit/{modules,scaffold,commands,baseline}.md`, `scratchpad/smoke/matrix.md`.

---

## 1. What dkify is for (the essentials)

One sentence: **dkify gives any repo a spec-driven workflow that every agent (Claude, Codex, Goose) runs the same way, with guardrails that actually hold, and gets out of the way.**

| # | Essential capability | Expectation |
|---|---|---|
| E1 | Install | `curl … install.sh \| bash` installs from `main`, no release, no pin |
| E2 | Scaffold | `dkify init` in any repo (empty, Node, Python, uv workspace, Go) in < 1 s, offline, with a small, readable footprint |
| E3 | Central shared files | commands, templates, scripts, hooks and reference live **once** per machine; updating dkify updates every project with no per-repo churn |
| E4 | Local override wins | a file at the same relative path under `.dk/` in the repo beats the central one, for **every** shared file, not only command bodies |
| E5 | One body → every agent | one canonical command body renders to each agent's native surface |
| E6 | Pipeline | constitution → specify → clarify → plan → tasks → analyze → stage → implement → checklist, run **by the agent, in context, transparently** |
| E7 | Implement with gates | each task is verified by the project's gates; red is rolled back, green is committed. The agent runs the loop and can see it |
| E8 | Parallel waves | safe parallelism comes from the dependency graph (`[needs:]`, files touched); worktree isolation |
| E9 | Guardrails that block | plan-before-edit and tag check **block** (exit 2) and tell the agent why |
| E10 | Tags | principle tags with executable enforcement, run locally and in CI, failing closed |
| E11 | Memory | principles, decisions, lessons (bounded) the agent reads before work |
| E12 | Context | one AGENTS.md that tells the truth; CLAUDE.md = `@AGENTS.md` |
| E13 | Attribution | author and trailer rule, enforced at commit |
| E14 | Offline by default | nothing needs a network, a control plane or an API key |

## 2. What is actually true today

### Headline numbers

| | v1.0 (187e1448) | now |
|---|---|---|
| src Python | 9.8k lines | **69.5k** lines (7×) |
| tests | 37 files | 303 files / **87k** lines (bigger than src) |
| Python shipped inside templates/ | — | **~55k** lines (packs 33k, dkd 12k, plane 4k, typesafe 4k) |
| CLI | a handful of commands | **42 groups / 178 leaf commands**; ~20 groups never referenced by any body, hook or script |
| init footprint | — | 97–147 files, plus a **105 MB `.dk/.venv`** with the runtime on (7–9 s on a Python repo) |
| dk-implement | agent does the work in context | agent told to run `dkify implement run`, which spawns a nested headless agent per task |
| Code reachable from init/upgrade/check/tag/context | — | 168 modules, **53.7k lines (77% of src)** — the core imports the optional code |

LOC by class: **CORE 30%** · OPTIONAL 58% · BLOAT 10% · DEAD 1%.

### Capability scorecard

| # | State | Evidence |
|---|---|---|
| E1 Install | **Works, overbuilt** | install.sh dev channel installs main (1.6 s). The certified channel, `pin.py`, `launcher_ownership`, `release_baseline`, `updater`, `update_schedule`, `upgrades_cli` and `release.yml` add ~1k src, ~1.5k tests and 260 lines of workflow for a pin that is meaningless on main (every commit reports rc4). `pin.enforce` wraps every command (`cli.py:6`). |
| E2 Scaffold | **Partial** | Works with a correct install. It **crashed** with the repo's own `.dk/.venv`: its editable install carries 2.5.1 metadata with no `ruamel`, and `sparse_migrate.convert` (`:97-100`) turns a fallback *warning* into a fatal error for every non-Python stack. It is **not atomic**: config.yaml and sqlite are written before the crash (`init_steps.py:480-486`), and the retry then refuses. It writes `name: .`, a 60-line `plane:` block while Plane is off, distributor **on** by default, a sqlite db, 14 `.dk/templates`, 14 `.dk/scripts`, a Makefile into a Node repo, and says "Created 44 files" while writing 97. |
| E3 Central files | **Missing** | 114 of 147 generated files are byte-identical across projects and still copied into each repo. Skill bodies hardcode `.dk/scripts/…`, `.dk/templates/…` and `.dk/commands/reference/…`, which forces the copies. |
| E4 Local override | **Partial** | Works for command bodies only (`command_bodies.select`: override → legacy → wheel). Nothing else resolves this way. Seed refresh covers 2 files. |
| E5 One body → agents | **Works** | Renders to claude/codex/goose. Each changed template means 3 agent files + manifest churn in every repo. |
| E6 Pipeline | **Works for specify/clarify/plan/tasks**; analyze now calls 4 `dkify graph` commands and a paid LLM (`jev_run.py`) | Bodies grew 2–4× with history narration ("this used to…", "until v1.0 nothing called it"), stale paths (`templates/scripts/read-stage-status.sh`, `.dk/extensions.yml`), a range syntax the CLI does not have (`/dk-implement T010-T017`), contradictions (dk-distribute's reviewer claims), and a "LAST ON PURPOSE … 22 commands" comment in every SKILL.md. |
| E7 Implement | **Overbuilt, black box** | `pipeline/implement.py` 2,046 lines + runtime/ledger/refinement. `implement begin` dumps a traceback (`RefinementRequired`) before `graph adopt`, and `graph adopt` demands a `## Clarifications` section. The pytest gate returns exit 5 on a fresh project when code precedes its test. |
| E8 Waves | **Works** (`dkify graph` all subcommands OK) | But waves live behind a CLI the agent cannot see into, and swarm is a separate Python orchestrator. |
| E9 Guardrails | **Broken** | `plan-before-edit` and `tag-check` **exit 1**, which Claude Code does not treat as a block (`agents/claude.py:130,174,209`, rendered hook lines 72/116 and 32), and tests pin 1. `cross-repo-edit` warns on stderr with exit 0, so the model never sees it. On a fresh project tag-check prints "BLOCKED … zero tag checks ran" on every edit. The Pre and Post matchers disagree on MultiEdit. Hooks use cwd-relative paths and the `dkify` on PATH. |
| E10 Tags | **Works locally, broken in CI** | The scaffolded CI exits 0 when dkify is missing and passes when zero checks ran (`github-ci.yml:56-57,65`). A fresh scaffold activates zero tags. |
| E11 Memory | **Partial** | This repo's `lessons.md` is 520 lines, with no pruning. |
| E12 Context | **Partial** | The generated block overclaims ("enforced", "distributor off" while init turns it on). |
| E13 Attribution | **Partial** | A rule in a file, not enforced at commit. |
| E14 Offline | **Partial** | `config/refresh.maybe()` runs on most commands and can call OpenRouter (5 s timeout). `doctor` warns about OpenRouter keys and the dkd runtime with the distributor off. SessionStart runs `distributor-status-brief.sh` (≈600 ms) on every session. |

### Other defects found

- **`dkify namespace name`/`resolve` crash** (rich `MarkupError`), and AGENTS.md tells every agent to run it.
- **`pack new` writes into the dkify install tree** (site-packages on a uv install), whatever the cwd is.
- `verify-feature-dir.sh` always fails once tasks.md exists (grep on `"FEATURE_DIR":"` vs `"FEATURE_DIR": "`).
- `create-new-feature.sh --short-name "a b"` creates `.dk/specs/002-a b`.
- `upgrade --check` prints "Up to date" and exits 2; `pack add` leaves AGENTS.md and .goosehints as "added" (#503); toggling the distributor leaves permanent drift.
- `check` rates a missing `.dk/.venv` as FAIL while `doctor` rates it WARN.
- The rc4 uv-workspace problems are all confirmed in code (`setup-runtime.sh:222-270`, `doctor_checks/runtime.py:67-70`, stack detection only at init). They all come from the per-project venv.
- Seven `tasks.md` parsers, five dkd loaders, ~10 atomic-write implementations, three config migrators, and two control-plane client families (Carbon and DK-OS).
- dkify and the vendored dkd import each other, so the distributor cannot be removed without cutting that cycle first.
- The dogfood loop is broken. CLAUDE.md tells agents to test with `.dk/.venv`, which is stale, so 185 of 325 `-k init` tests fail locally while CI (fresh install) passes. Nothing checks the venv against `pyproject.toml`.
- The working tree has uncommitted deletions of `.github/workflows/*`, `.goose/*`, `.vscode/settings.json` and `index.html`. The workflows are copied under `_research/unify/workflows/`.

### Research docs vs the owner's goals

The baseline in `_research/unify/dkify.md` has 83 BL items and 18 DK-U items. Re-triaged: **29 essential, 32 nice-to-have, 40 out of scope** (dkify's own CI governance, GitHub objects as files, DK-OS telemetry and run sync, advanced roles, pinned-image rollout). Of its stages, S1 (hooks), S2 (CI template only), S5 (tags) and S7 (context) are essential. S3, S4, S9, S11, S12 and S13 are out.

From the field guide and the plugin proposal:
- **Keep:** the central install idea, scaffold prune, splitting init/upgrade/doctor, and one version source.
- **Contradicts the goals:** the marketplace, lock, cache, git hardening, customer scopes, signed provenance, the pin-aware launcher, `dkify watch`, all DK-OS wiring in core, and most v4 proposals. Spec 016 is an eight-stage package manager.

## 3. Target architecture

```
MACHINE (install.sh, refreshed by re-running it)
~/.dk/
  share/                         # the central copy: one per machine
    commands/  dk-*.md           # canonical bodies + reference/
    templates/ spec, plan, tasks, checklist, context …
    scripts/   create-feature, check-prereqs, gates-run, read-stage …   (bash only)
    hooks/     plan-gate.sh, tag-gate.sh                                 (bash only, exit 2)
  bin/dkify                      # small CLI: init, sync, check, tag, graph, doctor
  {models,gates}.yaml            # optional machine layer (already supported)

REPO (thin, project-owned; ≈15–25 files)
AGENTS.md                        # generated block + project notes
CLAUDE.md                        # @AGENTS.md
.claude/settings.json            # hooks → central scripts (+ enabledPlugins if the plugin route is chosen)
.claude/skills/dk-*/SKILL.md     # only if the agent cannot load them centrally (see decision D3)
.dk/
  config.yaml                    # ≤ 15 lines: agents, profile, stack; no dormant blocks
  gates.yaml                     # only if it differs from the stack preset
  tags.yaml
  memory/  principles.md decisions.md lessons.md
  specs/   <NNN-feature>/…
  overrides/<same relative path as share/>   # LOCAL OVERRIDE WINS, for every shared file
.github/workflows/dk.yml         # fails closed; runs `dkify check` / `tag check`
```

**Resolution rule (one function, used everywhere):** `.dk/overrides/<rel>` → `~/.dk/share/<rel>` → the installed wheel's `templates/<rel>`.

- Skill bodies stop naming `.dk/scripts/…`. They call `dkify run <script>` (a 5-line resolver) or a path the renderer resolves.
- Rendered agent files still exist only where the agent insists. For those files the manifest records the hash; `dkify sync` refreshes them, and an override edit re-renders.

**What leaves core:**
- **Deleted:** packs, Carbon clients, marketplace/, pin and certified release, migration and compat shims, and speculative triage/refinement/fidelity.
- **Extracted to an optional package** (`dkify-ops`, separate repo, not installed by default): distributor/dkd, the headless implement, swarm and auto runners, the execution worker, mesh, DK-OS enrollment and run sync, telemetry, fleet, services, store and auth.
- **Unaffected by the extraction:** DK-OS keeps its rc3-pinned runner image.

**Budgets:**

| Measure | Target |
|---|---|
| `init` time | < 1 s, offline |
| repo footprint | ≤ 25 files |
| per-project venv | none |
| hook latency | < 50 ms (pure bash, no Python) |
| CLI startup | < 150 ms |
| core src | ≤ 15k lines |
| core test suite | < 3 min |

## 4. The reconciliation harness: how issues are found and proven fixed

Before touching code, build the thing that tells the truth, then let every stage be judged by it.

1. **Acceptance suite** (`tests/acceptance/`): black-box only. It installs from the working tree via `install.sh` into a throwaway `UV_TOOL_DIR` and `HOME`.
   - **Fixtures:** empty, Node/pnpm, Python, uv workspace, Go, and an existing repo with its own AGENTS.md, CI and commitlint.
   - **Per fixture, it asserts:** init exit 0, time budget, file budget, no network (sandbox `DK_API_BASE` to a dead port and fail on any socket), idempotent re-init, clean `sync --check`, and atomic failure (inject a fault and check the tree is untouched).
2. **Hook contract tests:** feed real Claude Code payload JSON to each hook and assert the exit code (2 = block), stderr/JSON feedback and latency < 50 ms.
3. **Skill lint:** for every rendered body:
   - every referenced path and command resolves;
   - no history narration (a regex list);
   - no stale counts;
   - a size budget per body;
   - every `dkify …` call is on an allowlist of deterministic tools.
4. **Override conformance:** for each shared file class, drop an override and assert that it wins, on each agent surface.
5. **Agent e2e (nightly/manual):** `claude -p` (and codex exec) run `/dk-specify → /dk-plan → /dk-tasks → /dk-implement` on a toy brief in a fixture. It asserts the artifacts exist, a gate ran, and red is rolled back.
6. **Capability ledger** (`.dk/specs/0NN-lightweight/capabilities.yaml`): each of E1–E14 maps to the acceptance tests that prove it, plus its status. `dkify doctor --self` prints it. A stage closes only when its capabilities go green in this ledger.
7. **Dogfood guard:** a check that the dogfood `.dk/.venv` (or its replacement) matches `pyproject.toml`, so today's stale-venv false alarm cannot recur.

**Execution model:** one spec (`0NN-lightweight`), one stage = one PR, each ending with the acceptance suite green plus an independent review agent. The optional bulk work (deleting, extracting, rewriting bodies) fans out in parallel worktrees with a verify pass per unit. I will propose that as a workflow run only if you opt in.

## 5. Stages

| Stage | Name | Contents | Exit gate |
|---|---|---|---|
| **S0** | Truth first | Build the acceptance harness (§4 items 1–4, 6, 7) against **today's** main and record the red baseline. Fix the dogfood venv; add the guard. Restore or confirm the deleted `.github/workflows`. | the harness runs in CI; the baseline report is committed |
| **S1** | Guardrails that hold | Hooks become pure bash, exit 2, `$CLAUDE_PROJECT_DIR`, one matcher `Edit\|Write\|MultiEdit`, warnings as JSON `additionalContext`. "Zero checks ran" is a pass locally and fails closed in CI. Tests pin 2. The CI template fails closed. A commit-msg attribution hook. | E9, E10 and E13 green |
| **S2** | Amputate | Delete packs (src + 460 template files), Carbon clients, marketplace/, pin/certified/updater/release machinery, migration and compat shims, and triage/refinement/fidelity. Remove the `pin.enforce` wrapper and `refresh.maybe` from startup. Make CLI registration lazy. | ~20k lines gone; acceptance still green; startup < 150 ms |
| **S3** | Cut the tangle, extract ops | Break the dkify↔dkd cycle. Move distributor/dkd, the headless implement/swarm/auto/conductor runners, execution, mesh, DK-OS, telemetry, fleet, services, store and auth into `dkify-ops`. Core scaffold loses every `_ensure_*_block` for them. Config.yaml loses dormant blocks. | core ≤ 15k lines; `init` imports < 40 modules; E14 green |
| **S4** | Central share + override-everything | One resolver (`.dk/overrides` → `~/.dk/share` → wheel). install.sh populates `~/.dk/share`. Bodies call `dkify run <script>` instead of hardcoding paths. Init stops copying scripts, templates, reference and make. No per-project venv: gates run the project's own tooling (`uv run`, `pnpm`, `go`), which also resolves the uv-workspace bugs. `sync` replaces `upgrade`. | E2 (≤ 25 files, < 1 s), E3, E4 green across all fixtures |
| **S5** | Agent-native commands | Rewrite dk-implement to run in context: per task, run `dkify gates` (a thin, visible gate runner), commit on green, `git restore` on red. `[P]` waves go to native subagents in worktrees (absorbs swarm). dk-graph is folded into tasks/analyze, with `dkify graph waves` kept as the deterministic helper. Conductor merges into stage. Strip history, stale paths and footer comments. Fix the helper scripts (verify-feature-dir, slugify, setup-plan). | E6, E7, E8 green; skill lint green; agent e2e green |
| **S6** | Context and memory truth | The generated AGENTS block states only what is enforced. lessons.md gets a size cap and a pruning pass. `namespace` stops crashing, or becomes optional (decision D6). `doctor` is reduced to core checks. | E11, E12 green; all 14 capabilities green |
| **S7** | Migrate existing projects | `dkify sync --migrate`: removes the now-central copies whose hash matches a known pristine render, keeps edited ones by moving them into `.dk/overrides/`, and drops dormant config blocks. Pilot on hydrogen, then carbon and DK-OS. | pilot repos green; each migration commit contains only scaffold files |

S0 and S1 are small and safe, and they are worth doing whatever else you decide. S2–S4 are the big wins, and S5 is where "fast and transparent" is felt.

**Existing work in flight:**
- **Spec 015 (app harness, on main):** keep its renderer and fold it into the override model (`harness/<name>/skills` is just another source). Drop the registry, requires ranges and verify exit-code contract unless a consumer needs them.
- **Spec 016:** stop after Stage 1 and revert Stage 1 (its manifest schema 2 raised the rollback floor for no user benefit). Close PR #504.
- **3.1.0rc1:** not cut.

## 6. Decisions for the owner

| # | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | Strategy | **A. Prune in place on main** (stage by stage, harness-verified) · B. Rebuild core fresh from the v1.0 shape and port the good parts · C. Patch only (S0 + S1) and stop | **A.** The core that works (renderer, manifest, graph, tags, bodies) is worth keeping. B throws away real fixes (task-state correctness, rollback). C leaves the weight. |
| D2 | Optional subsystems | A. Delete outright · **B. Extract to `dkify-ops` (separate repo, unmaintained until needed)** · C. Keep in core behind flags | **B** for distributor, runners, mesh, DK-OS, telemetry and execution (DK-OS's runner uses execution). **A** for packs, Carbon, marketplace, pin/release and migrations. |
| D3 | How agents load central skills | A. Render into the repo (as now, but only skills) · B. User-level dirs (`~/.claude/skills`, `~/.codex/skills`, goose recipes) · C. A Claude Code plugin enabled per repo, plus user-level dirs for Codex and Goose | **Decide after an S0 spike.** User-level skills apply to every repo, including non-dkify ones, and precedence between user-level and project-level skills must be verified before relying on "local wins". A plugin is namespaced and opt-in per repo. The default until verified is A (renders only) plus central scripts, templates and hooks, which already removes ~70% of files. |
| D4 | Implement default | **A. Agent-native in-session loop with a visible gate helper** · B. Keep `dkify implement run` headless as the default | **A.** Headless moves to `dkify-ops` for CI or unattended use. |
| D5 | Releases | **A. Main only + sha stamp; delete certified channel, pin, launcher and release.yml** · B. Keep tags but drop the pin | **A**, per your direction. DK-OS keeps its rc3 image until it migrates. |
| D6 | Session naming / namespace | A. Keep in core (fix the crash) · **B. Move to `dkify-ops`; the AGENTS block stops instructing it** | **B.** It is fleet coordination, not the harness. |
| D7 | Per-project `.dk/.venv` | **A. Remove; gates use the project's own toolchain** · B. Keep, fix the uv-workspace bugs | **A.** It is 105 MB, 7–9 s, and the source of all three rc4 bugs. |
| D8 | Test suite | **A. Keep core tests that survive, add the acceptance suite, delete tests of removed code** · B. Rewrite from scratch | **A.** Target < 3 min. |

## 7. Immediate, zero-regret actions (can start on approval of this plan alone)

1. Re-sync the dogfood venv (`uv pip install -e .` into `.dk/.venv`) so local tests reflect main.
2. Decide on the uncommitted deletions (`.github/workflows/*`, `.goose/*`), which currently leave main with no CI in the working tree.
3. S0 harness + S1 hook fixes as the first PR pair.
