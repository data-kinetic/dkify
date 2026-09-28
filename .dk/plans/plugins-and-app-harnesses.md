*dkify · proposal for decision · v3*

# Proposal: Plugins for integrations, App Harnesses for apps

**Status:** v3, ready for decision. It adds §4b (marketplaces, visibility and scope, marketplace harnesses). The dkify maintenance session code-checked v1, v2 and v3 against dkify `4252405`, with every edit folded in. dk-data drafted it. Nothing is built until Nick approves; dkify#429 stays on hold until then.

**Date:** 2026-09-25 · **Target:** dkify 3.x (after the 3.0.0 tag; 3.0 is frozen to correctness fixes).

**Direction (Nick, 2026-09-25):**

1.  Packs were not elegant. Rename packs → **plugins**, meaning integrations with external systems (e.g. plane.so).
2.  A model that **leverages dkify's harness** but **places the harness alongside the app it serves** and **refers back** to dkify.
3.  dkify implements the dkify items. Apps build their app-specific skills in the app.
4.  (added in v3) A **private marketplace repo in data-kinetic** for private plugins **and harnesses**, with **public and private plugins separated**, and harnesses managed the same way. Reference example: `data-kinetic-projects/stryker-portfolio-dashboard` (branch `feat/readiness-v2-report-pack`, the exact GitHub name of the readiness-v2 work) and `stryker-apac-harness`.

**Research inputs:**

- dkify at `4252405`: pack mechanics, spec 013, \#136, `dk.plugin.registration.v1`, Plane wiring.
- `data-kinetic-research/active-work-agent-sync` (the atari-ai app harness).
- External practice: Claude Code plugins and marketplaces, Codex skills and plugins, Agent Skills, AGENTS.md (AAIF), MCP registry and auth, Gemini, Cursor and goose extensions, pre-commit, dbt, Terraform, APM.

------------------------------------------------------------------------

## 1. Why now, and what is different from \#136

\#136 ("Harness management: create, import, bundle, publish, run") was closed not planned on 2026-09-24. Its premise was a **harness marketplace**: create, import, bundle and publish harnesses between projects.

**This proposal does not revive that.** It separates two things \#136 mixed together:

|                        | Plugin (this proposal)                                                    | App harness (this proposal)                                                                                         | \#136 harness                  |
|------------------------|---------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------|--------------------------------|
| What                   | An integration with an **external system** (Plane, HubSpot, Plaid, Gmail) | **App-specific** agent tooling (skills, CLI, gates, rules)                                                          | Either                         |
| Where the source lives | Its own versioned repo or marketplace, **not the dkify wheel**            | **In the app repo**, next to the code it serves                                                                     | Imported into `.dk/harnesses/` |
| Distributed?           | Yes: pinned version, installed into many projects                         | **Repo-local: no, never** (it exists in exactly one repo). Marketplace harnesses (§4b) are distributed like plugins | Yes: bundle, publish, import   |
| dkify's role           | Installs, pins, renders, verifies                                         | **Renders from it and verifies it**; never writes into it                                                           | Hosts and moves it             |

The app harness needs **no import, bundle or publish path**, which were the parts \#136 found hard. It needs a manifest, a plan builder that reads from the repo (always included in `init`/`upgrade`/`--check`), a manifest owner with whole-harness removal handled in `reconcile_dropped`, `requires` enforcement, a non-`dk-` command-ID path, and a verify command. That is still much smaller than \#136's surface.

## 2. Terminology (amends spec 013's locked vocabulary)

| Term             | Meaning                                                                                                                                                                                                                                                                                                                                                             | Replaces                                                                                                                                                                                           |
|------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **dkify core**   | The engine and contracts: spec pipeline, renderer, gate runner, manifest/upgrade, schemas                                                                                                                                                                                                                                                                           | unchanged                                                                                                                                                                                          |
| **Plugin**       | A versioned, installable integration with an external system: skills plus an MCP server or CLI, a config schema, and named secrets. Distributed outside the wheel, pinned                                                                                                                                                                                           | today's integration-shaped pack (`connectors`), the **core** Plane integration (`.dk/plane/`, dk-plane/dk-business/dk-bind, the `plane:` config block), and spec 013's "plugin = exported package" |
| **Harness**      | Agent tooling for an app or a line of work, declared by `harness.yaml` (skills, a CLI, gates, rules). Two kinds: a **repo-local harness** (`harness/<name>/`, app-owned; dkify renders FROM it) and a **marketplace harness** (versioned, pinned, rendered INTO the consuming repo, dkify-owned; customised only through its seeded config, forked only by `eject`) | today's **domain packs** (cf, cap, gtm, pitch, ops, kw, ci) and copied-between-repos harnesses like the Stryker ground-truth harness                                                               |
| **Marketplace**  | A git repo that indexes plugins and harnesses. It declares `visibility: public\|private` and an optional `scope: customer:<slug>`. dkify resolves entries from it with the user's own GitHub auth                                                                                                                                                                   | today's "packs only ship inside the wheel"                                                                                                                                                         |
| **Agent target** | How one command body is rendered for one agent (claude, codex, gemini, goose, qwen, cursor, opencode)                                                                                                                                                                                                                                                               | avoids atari's "packs = renders" collision                                                                                                                                                         |

**Amendments this requires** (dkify owns them):

- Spec 013: D001, D003 ("extend dk.pack.v1, don't create dk.harness.v1"), D005, D015/D016, **NFR-002** ("No second Python venv", affected by plugin runtimes in §4), `contracts/vocabulary.md`, and the forbidden substitutions. Recorded as **A003** in `013/amendments.md` and in `memory/decisions.md`. 013 is sequenced third (after 009 and 010, per `ROUTING.md`), with 0/64 tasks done, so amending before implementation costs nothing.
- `dk.plugin.registration.v1`: realign it to "an installed integration plugin". Its `project`/`overlay` origins are the seed of app-harness registration. This schema is shared with **Carbon's `/orgs/:orgId/plugins`** store (013 `carbon-handoff.md`), so realigning it is a cross-repo change.
- Rename `src/dkify/harnesses.py` to `agent_clis.py` (and its `Harness` class) to remove the most confusing overlap. "harness" also remains in pack copy, 013's "domain harness", and Carbon's `/harness/runs` wire path; the vocabulary contract must say which uses are retired. (Not needed for 3.1.)

**Why "plugin" is right despite 013:** Anthropic, OpenAI (Codex), Cursor, VS Code and Gemini now all use "plugin" or "extension" for an installable integration bundle, and Agent Plugins 1.0 standardises that. Keeping 013's meaning would mean dkify's "plugin" disagrees with every agent it renders to.

## 3. The App Harness model

### Layout (in the app repo)

    <app-repo>/
    ├── harness/
    │   └── <name>/                    # e.g. harness/dataset/
    │       ├── harness.yaml           # manifest (dk.app-harness.v1), below
    │       ├── RULES.md               # app rules; referenced from AGENTS.md via dkify's generated block
    │       ├── skills/<verb>/SKILL.md # canonical skill bodies (Agent Skills format), authored once
    │       └── recipes/ … (optional)  # app data the CLI reads (e.g. dataset recipes)
    └── <app code>                     # the harness CLI lives in the app's own package and environment

### `harness.yaml` (dk.app-harness.v1)

``` yaml
$schema: https://…/dkify/schemas/dk.app-harness.v1.json
name: dataset                      # namespace: commands become dataset.<verb>
version: 0.1.0
requires:
  dkify: ">=3.1,<4"                # enforced at render and verify (dbt/pre-commit style)
  plugins: []                      # e.g. [plane@^1] when the harness needs an integration
cli:
  command: ["uv", "run", "dk-data"]        # invoked by subprocess only; never imported
  contract: dk.app-harness-cli.v1          # --describe --json lists verbs, exit codes 0/1/2/3
skills:
  - verb: onboard                          # /dataset.onboard
    source: skills/onboard/SKILL.md
    lane: mid                              # optional, reserved: requires dkify#431 (open PR); ignored until it lands
rules: RULES.md
gates: []                                  # optional: gate ids the CLI exposes for dkify's gate runner
worktree_setup: ["uv", "sync", "--frozen"] # optional, reserved: requires dkify#424 (open issue)
```

### What dkify does with it

1.  **Render from the harness.** Each `skills/<verb>/SKILL.md` is rendered to every configured agent target as `<name>.<verb>`. The rendered files are recorded in `.dk/manifest.json` with **`owner: app:<name>`**, so upgrade tracks them, prunes them when a skill (or the whole harness) is removed, and never confuses them with user files. Rendering is `SKILL.md` body only in v1. Each agent's renderer rewrites the frontmatter: claude and codex get name + description, gemini and qwen get TOML, and goose gets a YAML recipe. The description comes from `SKILL.md`'s own frontmatter (new; packs take it from pack.yaml). Other frontmatter keys are dropped, and sibling files in `skills/<verb>/` are not rendered. App harness plans are always included in `init`, `upgrade` and `--check`, not only behind `--packs`. Editing a `SKILL.md` without re-running `dkify upgrade` makes `upgrade --check` exit non-zero, so app PRs commit the source and its renders together, as with codegen. (The stale `dk.*` directories in dk-data are untracked pre-2.5.1 core renders; they need a separate core retirement fix, not an app owner.)
2.  **Never write into `harness/`.** The source belongs to the app; dkify only reads it.
3.  **Reference back.** `requires.dkify` is checked at render and verify (new enforcement; `dk.pack.v1`'s range is only format-checked today). `manifest.dkify_version` records the dkify version that last wrote the rendered files (provenance, not a pin). When plugins arrive (3.2), `dkify plugin add` records pins in `.dk/dkify.lock`, committed beside the manifest.
4.  **Verify (CI).** `dkify harness verify` checks:
    - the manifest validates against the schema;
    - the running dkify satisfies `requires`;
    - every `app:<name>` manifest row classifies as up-to-date: on disk == recorded hash == `render(source)` for each agent target (the same `classify` that `dkify upgrade --check` uses, scoped to this owner). 3.1 starts filling the manifest's `source_sha256` field (defined but never written today) for `app:` rows, giving a cheap "did the source move" test;
    - every command a skill names is listed by `cli --describe --json` (the atari pattern);
    - no rendered file contains the CI-skip token.

    It runs inside the app's existing required checks (for dk-data, the `unit` job), so no ruleset change is needed.
5.  **Rules into context.** `RULES.md` is referenced from AGENTS.md's generated block (#426: AGENTS.md is canonical, CLAUDE.md is a pointer). No per-agent rule files.
6.  **Environment.** The CLI runs in the **app's own environment** (dk-data: uv, Python 3.14). The seam is subprocess plus JSON. The harness CLI does not use `.dk/.venv` (which remains for core gates) and is never imported. A CLI in the app's own environment is not a dkify-managed venv, so NFR-002 holds for app harnesses.

### Namespace rule

- `dk-*` / `dk.*` belong to core (`normalize_command`).
- `<plugin>.<verb>` belongs to plugins.
- `<harness>.<verb>` belongs to app harnesses.
- dkify refuses a harness or plugin name that collides with a core command, another installed plugin, or another harness. **The slug `dk` is reserved.** Harness and plugin command IDs are `<name>.<verb>` and never pass through `normalize_command`, which only admits `dk-*`. The run ledger and execution contract therefore need a non-`dk-` command-ID path (a 3.1 item).

## 4. The Plugin model

- **Source:** one repo per plugin, or one dkify marketplace repo (for example `data-kinetic/dkify-plugins`), **not the wheel**. Each plugin is a directory with `plugin.yaml` (the evolved `dk.pack.v1` manifest: name, version, the top-level `dkify:` range (moved to `requires.dkify`), commands, `requires.env`, `requires.mcp_servers`, config `*.example.yaml`).
- **Install:** `dkify plugin add plane@1.2.0` fetches at a tag or SHA, renders `plane.<verb>` for every agent (manifest owner `plugin:plane`), seeds its config, wires MCP, appends `.env.example`, and records the pin in `.dk/dkify.lock` (committed, beside `.dk/manifest.json`). `dkify plugin update` bumps the pin.
- **Runtime:** a plugin with code runs it by subprocess from its own pinned environment (uv tool / pipx-style) or as an MCP server. This amends 013 NFR-002 ("No second Python venv") and the `.dk/.venv` one-interpreter rule (see §2).
- **Plane moves out of core into the first plugin:**
- the `plane:` block and `plane-bindings.yaml` / `plane.md` seeding leave core defaults;
- `--plane` becomes `dkify plugin add plane`;
- profile `full` stops rendering dk-plane/dk-business/dk-bind into projects that don't use Plane;
- its `.dk/plane/.venv` becomes the plugin's own pinned environment, installed only where Plane is used.
- `dk-business` also owns HubSpot/GitHub/Google/Slack MCP I/O, so moving it with Plane interacts with the connectors consolidation.
- **HubSpot/Gmail consolidate** into one `connectors` plugin (today HubSpot access is duplicated four ways).

## 4b. Marketplaces and visibility (v3)

### Why: the Stryker example

`data-kinetic-projects/stryker-portfolio-dashboard` and `stryker-apac-harness` have no plugin or marketplace mechanism today:

- **The ground-truth harness plan was copied, not shared.** `HARNESS-PLAN.md` exists in both repos with no version or link between them, and the two copies have **already diverged**. The collection pipeline and the gt-conduct engine exist only in `stryker-apac-harness`, while the dashboard re-built its own evidence slice. Improvements in one never reach the other.
- **The agent tooling is loose files.** The dashboard's `.claude/agents/*` workers (12 on main, 13 on `feat/readiness-v2-report-pack`: evidence-extractor, readiness-scorer, pack-analyst, …) have no manifest or version.
- **Privacy is repo visibility plus `.gitignore`.** The harness plan's P8 "public evidence boundary" keeps proprietary Stryker data out by an allowlist. Nothing in the tooling knows which content is customer-restricted.
- **Worth carrying forward:** deterministic CLI verbs as the only write path, with agents delegating to them (the gt-conduct engine contract); a pinned model per harness; gitignored run data, with only reviewed outputs committed.

A marketplace harness fixes the copy problem: the Stryker ground-truth harness is authored once, versioned, and pinned in each Stryker repo that uses it.

### Three sources, by visibility

| Source       | Repo                                                                          | Holds                                                                                                                                     | Who can resolve                           |
|--------------|-------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------|-------------------------------------------|
| **public**   | `data-kinetic/dkify-plugins`                                                  | generic integration plugins (Plane from 3.3, HubSpot/Gmail connectors, Slack) and generic harness templates                               | anyone                                    |
| **private**  | `data-kinetic/dkify-marketplace-private`                                      | org-internal plugins and harnesses: shared Data Kinetic tooling, internal system integrations, engagement templates with no customer data | org members with repo read                |
| **customer** | one private repo per customer, e.g. `data-kinetic-projects/stryker-harnesses` | customer-specific harnesses (the Stryker ground-truth and readiness harnesses)                                                            | only people on that customer's engagement |

- **Visibility belongs to the source, not the entry.** Each marketplace repo declares `visibility: public|private` in its index, plus an optional `scope: customer:<slug>`. "Customer" is a scope, not a third privacy level. The table's three rows are for readability. There is no mixed-visibility repo, so git access control is the enforcement and a mislabelled entry can't leak.
- **An app opts into sources in `.dk/config.yaml`.** The public source is the default. `private` and `customer:<name>` are added explicitly (for example, the Stryker repos add `customer:stryker`).
- **Auth is the user's own GitHub credentials** (`gh auth` / `GH_TOKEN`). dkify never stores a token. Missing access is a hard, named error ("needs read access to data-kinetic/dkify-marketplace-private; run `gh auth login`"), never a silent skip.
- **Leak prevention:** content can only be rendered into, or exported to, a consumer that pins the **same source**. Every **outbound path** refuses content from a `private` source unless the destination is that same private source. Today those paths are **telemetry** and **Carbon sync**; in future, any marketplace build or export. A `customer:<slug>`-scoped source is never an input to any marketplace build or export except its own, so customer content can't reach the org-private marketplace or another customer's repos. Refusals are clear errors, not silent filtering. Tests prove a private or customer entry can never reach a public artifact or another scope. A customer name in a public-source entry blocks review. A second customer needs only a new scoped source, not a new visibility value.

### Marketplace repo layout

    <marketplace-repo>/
    ├── marketplace.yaml               # dkify index: visibility, entries[] {name, kind: plugin|harness, path, version, requires.dkify, description}
    ├── .claude-plugin/marketplace.json  # 3.3+: generated from marketplace.yaml for Claude-installable entries (see below)
    ├── plugins/<name>/                # plugin.yaml, skills/, CLI or MCP server, config *.example.yaml, required env names
    └── harnesses/<name>/              # harness.yaml, skills/, RULES.md, CLI with --describe --json, config *.example.yaml

- **Versioning:** each entry is released **per entry** as a git tag `<name>--v<semver>` (Claude Code's documented tag convention, chosen for compatibility), so moving one pin never drags in unrelated changes. `marketplace.yaml` lists the current version. **A published tag is immutable:** `marketplace validate` refuses a moved tag, and the lock's SHA would catch one anyway. CI runs `dkify marketplace validate` (schema, `requires.dkify` ranges, tag immutability, the leak rule, and from 3.2 a check that the layout could generate a valid Claude manifest later).

### Pinning and the lock

- `dkify plugin add <name>` and `dkify harness add <name>` resolve from the configured sources and render for every agent with a **version-free** manifest owner, `plugin:<name>` or `harness:<name>`. Owners match as exact strings, so a versioned owner would strand the previous version's rows after an update. Versions live only in the lock. Both commands write `.dk/dkify.lock`, committed, with one row per entry:
- `source`;
- the requested `ref` (tag);
- the resolved **commit SHA** (authoritative);
- a **source content hash** of the fetched entry.
- **Offline verification:** `harness verify` and `upgrade --check` (when nothing changed) compare the files on disk against the **manifest hashes** of what dkify rendered, and never touch the network, so CI works without private-repo access. A marketplace source isn't in the consuming repo, so any operation that must **re-render** (`update`, or `--check` after a pin or source change) first fetches the pinned SHA and checks it against the lock's source hash.

### Marketplace harnesses: ownership and forking

- **Owner prefixes are deliberately different:** repo-local harnesses use `app:<name>` (dkify renders from app-owned source), and marketplace harnesses use `harness:<name>` (dkify-owned renders of a pinned source).
- **Rendered files are dkify-owned,** as with core: a local edit is classified **LOCAL**. It is kept and reported, and `--force` replaces it with a backup.
- **Customisation** goes through the harness's declared config (seeded, project-owned), never through edits to rendered files.
- **`dkify harness eject <name>`** copies the source into `harness/<name>/` as a repo-local harness and drops the pin. It is the only way to fork, and it keeps one ownership rule.
- **How this relates to \#136 (explicitly re-opening a line v2 drew):** \#136 tried org-API publish and pull of bundles that carried Python runtimes. This model uses git repos as the source, and the runtime is still subprocess plus the JSON contract, with nothing vendored into `.dk/.venv`. Repo-local harnesses (dk-data's `dataset`) are unchanged by this section.

### Claude Code and Codex compatibility

- **dkify stays the resolver.** Its value is rendering one source to all seven agents, plus lanes, gates and the manifest. Native marketplaces serve one agent each.
- **From 3.3, where cheap, the marketplace is also a valid Claude Code marketplace** (deferred from 3.2 because it adds a second compatibility surface on an external schema that changes independently; do it once a Claude-only consumer needs direct install). dkify generates `.claude-plugin/marketplace.json` from `marketplace.yaml` for Claude-installable entries. Same-repo plugins use relative-path sources, and a plugin living in another repo uses a `github`/`git-subdir` source with `ref` and `sha` pinning (verified against the current Claude Code marketplace reference). A Claude-only user can then `/plugin marketplace add data-kinetic/dkify-plugins`, and private repos work through the user's git credentials or claude.ai org sync.
- **Codex reading `.claude-plugin/marketplace.json` is not documented.** dkify's own rendering covers Codex.
- **No shared settings keys:** dkify never writes `extraKnownMarketplaces` or `enabledPlugins` in `.claude/settings.json`, so a repo can use both mechanisms without dkify touching keys it doesn't own.

## 5. Migration and deprecation (no 3.0 break)

| Phase    | dkify                                                                                                                                                                                                                                                                                                                                                                                                                                           | Projects                                                                                            |
|----------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------|
| **3.1**  | `dk.app-harness.v1` schema; app plan builder (always in init/upgrade/`--check`, context block lists the commands and points at RULES.md); owner `app:` with whole-harness removal in `reconcile_dropped`; `requires.dkify` enforcement; non-`dk-` command-ID path; `dkify harness verify` (scoped `upgrade --check` + requires + `--describe`); namespace rule (`dk` reserved). `dkify pack add` keeps working and warns "packs are deprecated" | dk-data's dataset harness is the first consumer (§6)                                                |
| **3.2**  | Plugin mechanics and **marketplaces**: `marketplace.yaml`, the public (`dkify-plugins`) and private (`dkify-marketplace-private`) sources, visibility and the leak rule, auth errors, pin + `.dk/dkify.lock` (SHA + content hash), offline verify, `dkify plugin add/update/remove`; **`connectors` as the pilot**                                                                                                                              | Early adopters                                                                                      |
| **3.3**  | Plane → `plane` plugin (about 6k vendored lines, the config block, seeds, configure steps, 21 test files); generated `.claude-plugin/marketplace.json` for Claude-installable entries                                                                                                                                                                                                                                                           | Projects that use Plane run `dkify plugin add plane`; others lose the unused Plane files on upgrade |
| **3.4**  | **Marketplace harnesses** (`dkify harness add/update/eject`, owner `harness:<name>`, version in the lock) and **customer** sources; pilot: the Stryker ground-truth harness moves to `data-kinetic-projects/stryker-harnesses` and is pinned in both Stryker repos                                                                                                                                                                              | Stryker engagement repos                                                                            |
| **3.5+** | Domain packs (cf, cap, gtm, pitch, ops, kw, ci) migrate to app harnesses in the repos they serve via `dkify pack eject <slug>`; `harnesses.py` rename and vocabulary retirement                                                                                                                                                                                                                                                                 | The owning repos adopt them; `pack add` is removed in 4.0                                           |

## 6. dk-data under this model (re-plan of dkify#429, tracking dk-data#371)

- dk-data gets **`harness/dataset/`**: `harness.yaml`, `RULES.md`, and `skills/onboard/SKILL.md` (plus `status`, `doctor`, `retire` as needed), rendered as `/dataset.onboard` and so on.
- The **deterministic CLI stays in dk-data** (`dk_data.runtime.cli`, `uv run dk-data`), with the `catalog/` registry, gates, lint, recipes and the in-cluster state path exactly as spec 025 designed. It implements `dk.app-harness-cli.v1` (`--describe --json`).
- **Ownership:**
- dkify builds the 3.1 items (schema, app plan builder and rendering, `app:` owner and removal, `requires` enforcement, command-ID path, verify, namespace rule).
- dk-data builds everything under `harness/dataset/` and the CLI, as PRs in dk-data (per the repo-owns-the-work rule). That covers PR-1 to PR-7 from spec 025; D1 (the generic `dataset` pack) is dropped.
- **Order:** PR-1 (registry + seed) and PR-2 (lint) don't depend on dkify and can start now. The skill rendering (old PR-6) waits for dkify 3.1. Until then `harness/dataset/skills/` exists and is used by hand, and `verify` joins CI when 3.1 ships.
- **Clean-up:** retire dk-data's stale `.claude/skills/dk.*` and `.codex/skills/dk.*` directories (pre-2.5.1 core renders, untracked in its manifest) with a `git rm` in dk-data now. Separately, dkify should retire legacy `dk.*` render directories whose bytes match a known pristine render.

## 7. Decisions for Nick

1.  Adopt the vocabulary: **plugin = external integration**, **app harness = repo-local app tooling**, amending spec 013 (§2).
2.  Reverse \#136's "no out-of-wheel sources" for **plugins and marketplace harnesses**, sourced from git marketplace repos (§4b). **Repo-local** harnesses are never distributed. The \#136 difference: git sources and subprocess-plus-JSON runtimes, with no bundled Python runtimes and no org-API publish.
3.  Move **Plane out of core** into a plugin (3.3), after plugin mechanics prove out on `connectors` (3.2).
4.  Migrate the **domain packs** to app harnesses in their owning repos (3.5+), with `pack eject`.
    - Adopt **marketplace sources by visibility and scope**: public `data-kinetic/dkify-plugins`, private `data-kinetic/dkify-marketplace-private`, and per-customer private repos scoped `customer:<slug>` (first: `data-kinetic-projects/stryker-harnesses`), with the same-source leak rule, per-entry immutable tags (§4b).
    - Allow **marketplace harnesses** alongside repo-local ones, owned by dkify, customised through config and forked only by `eject` (3.4, piloted on the Stryker ground-truth harness).
    - Re-plan **dkify#429** (tracking dk-data#371) as above: PR-1/PR-2 start now; skills render once dkify 3.1 lands.
