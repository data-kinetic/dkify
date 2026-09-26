# Brief: v3 optimisation — plugins, harnesses, scaffold footprint, code clean-up

Date: 2026-09-26 · Status: recommendations for decision (no code changes yet)
Source proposal: "Plugins for integrations, App Harnesses for apps" v3 (https://claude.ai/artifact/LD769uS834Kkxq6UZzWumE), tracked as dkify epic #446 with #439–#445.
Evidence: `01-backlog.md` (issue triage + code-health scan), `02-scaffold.md` (scaffold inventory), `03-external.md` (Claude/Codex/Gemini/goose/Cursor formats, harness templates, public/private practice), `04-dkos.md` (DK-OS-v3, read-only). dkify main at `4ed5db2` (v3.0.0rc1) plus #450.

## 1. The scaffold: what is in every repo today

A default `dkify init` (dev profile, six agents) writes **382 files / 2.7 MB**, plus a 137 MB gitignored venv. **371 of the 382 are byte-identical across projects.** In DK-OS-v3, 32% of all tracked files (270 of 842) come from dkify; its 12 upgrades in 3 days touched 264 files, half of them the vendored distributor.

Classification, checked against what each agent CLI and CI actually reads from the repo:

| Class | What | Files | Verdict |
|---|---|---|---|
| Project-owned, must stay | `config.yaml`, manifest, memory, specs, plans, seeded yaml | 22 | keep |
| dkify-owned, must stay in repo | per-agent renders (121), context files, hooks, MCP settings, Makefile, `ci.yml`, the two CI scripts, the Jev gate | ~150 | keep: agents and CI discover them **in the repo**; the hosted worker trusts only tracked files |
| **No-regret move to the central install** | `.dk/distributor/` (125 files, incl. **71 of dkd's own tests, which every consumer's `make test` runs**), `.dk/templates/`, typesafe tests, duplicate `github-ci.yml`, logos, mesh/plane docs when those are off | **162 files / 1.47 MB** | move |
| Needs a decision | `.dk/commands/` (31 canonical bodies) and 12 non-CI bash scripts | 45 | Q2 |

**Recommendation: prune first, then run dkd from the installed dkify. Not a full move to user-level installs.**

1. **Prune now** (one PR): drop ~100 files per project, stop running dkd's tests in consumer CI, record the 147 currently-unmanifested files in the manifest so upgrade and doctor can see them.
2. **dkd runs from the installed wheel, pinned per project.** The wheel already ships dkd, and `vendored_dkd_is_stale` already treats the repo copy as a cache. Enforce `config.yaml: version` (recorded today, never checked), build dkd's venv under `~/.dk/runtimes/dkd-<ver>/`, and `.dk/distributor/` disappears. That alone removes 125 files and about half of upgrade churn, and fixes the silent "vendored dkd older than the CLI" skew.
3. **Do not move the agent renders to user-level installs.** Every global mechanism (Claude plugin, `~/.codex/skills`, Gemini extensions, opencode global commands) breaks per-project pinning and cloud agents that only see the repo. The renders are 670 KB, identical, regenerated mechanically; the weight is dkd.

Two facts that shape this: the repo is not usable without dkify installed today (every rendered command calls `dkify …`), and the vendored dkd is not offline-installable either (its bootstrap still hits PyPI).

## 2. The plugin/harness split: where v3 is now wrong

Current external practice contradicts four points of v3; correct them before anything is built:

- **Codex reads `.claude-plugin/marketplace.json`.** Codex has had a plugin marketplace since 2026-03 and reads the Claude catalog format (verified in `codex-rs/core-plugins/src/marketplace.rs`), as do Qwen and VS Code. v3 said the opposite and deferred the generated catalog to 3.3. One generated catalog now covers four agents: **generate it in 3.2**, using the dual-catalog layout `bmad-plugins` already proves (`.claude-plugin/marketplace.json` + `.agents/plugins/marketplace.json` over one `plugins/<name>/` tree; relative/`git-subdir` sources only; no `bin/`; version only in `plugin.json`).
- **Dotted skill names are invalid.** Agent Skills requires hyphenated names matching the directory; opencode enforces it. `dataset.onboard` breaks that; dkify already fixed the same thing once (`dk.*` → `dk-*`). Render skills as **`<name>-<verb>`**.
- **Gemini and Qwen no longer need TOML**; both read `SKILL.md`. Gemini cannot be served from a monorepo marketplace (needs `gemini-extension.json` at a repo root), so it stays on dkify's own rendering.
- **"Agent Plugins 1.0 standardises this" is overstated.** Anthropic and Google are not parties; it covers only skills + MCP. Fix the wording; keep the design.

Confirmed as designed: `<name>--v<semver>` tags, ref + SHA pinning, user's own git credentials never stored, one visibility per repo, and the content-hashed lockfile (which none of Claude, Codex or Gemini has; make it timestamp-free like Vercel's `skills-lock.json`). Native catalogs are a convenience lane, dkify stays the resolver, and **customer-scoped repos emit no native catalogs by default** (auto-update and org sync copy content into caches). Proposed repo trees for the public, private and customer marketplaces, and the harness-manifest fields to borrow (spec-kit `requires.tools`, `provides.config`, `effect`; Claude `renames`, `userConfig.sensitive`), are in `03-external.md` §7.

## 3. Code clean-up ("more efficient")

71 open issues: 7 plugin/harness, 6 clean-up, 4 scaffold footprint, 36 bugs (~20 are dkd follow-ups from DK-OS-v3), 9 DK-OS, 9 other. Top clean-up items, all currently without an issue:

1. **Four giant functions:** `doctor.collect` (1,355 lines), `run_upgrade` (950), `init_command` (824), `implement_task` (625). Every v3 phase edits init, upgrade and `--check`: split init and upgrade **before 3.1**.
2. **One tasks.md parser.** dkify re-implements the row parser it already loads from dkd (`continues_row`, `held_back`, `unmet_dependencies`).
3. **Other dkify/dkd duplicates:** redaction, run ids, verdict validation, rollback, `plan_waves`, four copies of `_atomic_write`. Prerequisite for #368.
4. **Retire `harnesses.py` before 3.1:** a second MCP-config renderer whose name collides with `dkify harness`.
5. **Test suite:** 88 test files run a full `dkify init`; one cached scaffold per profile cuts the 20-minute serial run substantially.
6. Also: split `packs/__init__.py` (1,208 lines) so `plugin.yaml` reuses the installer (3.2 prep); one way to load dkd (three today); a deprecation register with target versions; one Rich-escaping error helper (#360's whole class); retire the ARC execution server (#368).

Backlog hygiene: close #245 (fixed by #339), #319, #386; ~10 merges; re-scope #246 and #263. Full table in `01-backlog.md`.

## 4. DK-OS-v3

DK-OS-v3 has **no** dkify pack, plugin or marketplace code: the V3 port dropped Carbon's plugin store, its dkify install has `packs: []` and every manifest owner is `core`. The split breaks none of the six contracts it vendors (run.sync.v2, graph.v1, stage-status.v1, execution.v2, routing.v1, mesh.v1). Its vocabulary clashes hard: "plugin" = signed agent-client package (`PluginRelease`), "harness" has three meanings (API gateway, dkify itself, agent runtime), `Workflow kind=pack` exists. A DK-OS **Connector** is the closest thing to a v3 plugin.

Recommendation: DK-OS should **not** become the org registry. Git marketplaces plus `dkify.lock` stay the source of truth; DK-OS mirrors and governs (org allowlist and pins via central config #419; inventory via run sync; policy gates). Its E2B runners bake in only the dkify wheel, so running a plugin or harness in a sandbox needs either pre-resolved content in the execution request or private-marketplace credentials in the env allowlist. Any inventory change to `dk.run.sync.v2` must be additive.

## 5. Proposed ordering

| Step | Content | Gate |
|---|---|---|
| 0 | Backlog hygiene (close/merge), spec 013 amendment A003 (#444) | none |
| 1 | **3.0.x hygiene batch:** scaffold prune (§1.1), split init/upgrade (§3.1), retire `harnesses.py` (§3.4), dkd-from-wheel with enforced pin (§1.2) | Q1–Q4 |
| 2 | 3.1 repo-local harnesses (#439) with `<name>-<verb>` rendering | Q7 |
| 3 | 3.2 plugins + marketplaces + lock + generated Claude/Codex catalogs (#440) | Q8, org-repo creation approval |
| 4 | 3.3 Plane → plugin (#441); 3.4 marketplace harnesses + customer scope (#442); 3.5 domain packs, vocabulary retirement (#443) | as approved |

## 6. Questions only the owner can answer

**Scaffold**
1. May dkify **refuse to run when the installed version ≠ the project's `config.yaml: version`** (with `uvx dkify@<pin>` as the escape hatch)? This is the pin that makes moving dkd central safe.
2. Is `.dk/commands/` a per-project **customisation point**, or a pure copy? CLAUDE.md says "edit the canonical copy", but DK-OS-v3 has zero edited generated files. If a copy, it moves central too.
3. The DK-OS hosted worker requires command bodies **tracked in the pinned checkout**. Is a wheel-digest pin an acceptable replacement?
4. Should dkify's own dkd tests keep running in every consumer's CI? (Recommended: no.)
5. Should seeded data files (`prices.yaml`, `models.yaml`, `gates.yaml`) hold only **sparse overrides** on top of packaged defaults, via the existing `packaged < ~/.dk < .dk` registry chain?
6. Is `cursor` a supported agent? It works and DK-OS-v3 uses it, but `init --help` does not list it.

**Split**
7. Accept `<name>-<verb>` (not `<name>.<verb>`) as the rendered command form?
8. Generate the Claude/Codex-native catalog in **3.2** rather than 3.3, as a convenience lane with dkify still the resolver, and **no native catalogs for customer-scoped repos** by default?
9. Should DK-OS's `Workflow kind=pack` (ops, gtm, cf) become harnesses, and is a DK-OS Connector the server-side twin of a plugin?
10. Should `PluginRelease` be renamed in DK-OS to free the word "plugin"?

**Ordering**
11. Do the hygiene items in step 1 go **before 3.1**? Recommended: yes for the scaffold prune, the init/upgrade split and the `harnesses.py` retirement.

## 7. Decisions (Nick, 2026-09-26, in-session)

| # | Decision |
|---|---|
| 1 | **Enforce the version pin.** dkify refuses to run when the installed version ≠ `config.yaml: version`; `uvx dkify@<pin>` or `dkify upgrade` is the remedy. Per-project pins; `~/.dk/runtimes/<ver>/` for multi-version machines. |
| 2 | **`.dk/commands/` is a pure copy → move central.** Bodies are read from the installed wheel; a project overrides one command via `.dk/overrides/commands/<name>.md`. |
| 3 | **Hosted worker trusts a wheel-digest pin** instead of tracked command bodies. DK-OS pins the digest in its runner image. |
| 4 | **dkd's own tests leave consumer CI.** They stay in the dkify repo and wheel acceptance only. |
| 5 | **Centralise `prices.yaml` / `models.yaml`** (sparse per-project overrides on packaged defaults), **and refresh them from OpenRouter's latest whenever dkify starts** (the existing `distributor sync-models` path becomes automatic, cached, offline-tolerant). `gates.yaml` also becomes sparse. |
| 6 | **`cursor` is experimental:** keep it working, label it experimental in `--help` and docs, no CI-coverage guarantee. |
| 7 | **`<name>-<verb>` everywhere** for rendered commands (core, plugins, harnesses). |
| 8 | **Native Claude/Codex catalog generated in 3.2**, dkify stays the resolver; **no native catalogs for customer-scoped repos** by default. |
| 9 | **DK-OS:** `Workflow kind=pack` (ops/gtm/cf) become harnesses; a DK-OS Connector is the server-side twin of a dkify plugin (a plugin declares the Connector it needs). |
| 10 | **DK-OS renames `PluginRelease`** (e.g. `ClientRelease`) now, before GA, with the glossary fix. |
| 11 | **Hygiene batch before 3.1:** scaffold prune + central dkd, split init/upgrade/doctor, retire `harnesses.py`, cached test scaffold, backlog close/merge. |

Decisions 9–10 are DK-OS work; dkify files them on DK-OS. Decision 5's auto-refresh is a new item (not in the research above) and needs its own issue: startup refresh with a TTL, an offline/no-key fallback to the packaged snapshot, and a `--no-refresh` flag for CI.
