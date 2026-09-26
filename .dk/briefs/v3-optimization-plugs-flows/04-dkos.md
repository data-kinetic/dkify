# DK-OS-v3 vs dkify plugins/harnesses split

Everything below was read from /Users/nicholas/Code/DK-OS-v3 without changing it. Paths are relative to that repo.

## Headline

- DK-OS-v3 has **no** dkify-pack, dkify-plugin, marketplace or `dk.plugin.registration.v1` code. Carbon's `plugins/` store and `harness/` runs module were **dropped/rewritten** in the port:
  - `.dk/plans/2026-09-24-carbon-port-manifest.md:68` says `dk.plugin.registration.v1.json` and `plugins/` are dropped: "The plugin registry is not in V3".
  - `.dk/plans/2026-09-24-carbon-port-manifest.md:73` says Carbon's `harness/` (harness runs and scorecards) is rewritten into `apps/api/src/runs/`, and that "Harness" in V3 means the gateway (Workflows, Routines, Policy).
  - `.dk/briefs/004-dkify-execution-contracts/brief.md:86` explicitly leaves `dk.pack.v1` and `dk.plugin.registration.v1` unfiled.
  - So the `/orgs/:orgId/plugins` and `/harness/runs` paths the proposal names are **not present in V3**. The impact is on legacy Carbon only.
- DK-OS uses **its own** meanings for "plugin", "harness" and "pack", and all three collide with v3.

## Concept map (file:line)

| Concept | Where | What it is |
|---|---|---|
| "Harness gateway" | `.dk/memory/decisions.md:78-89` (D015); `.dk/memory/glossary.md:28`; `.dk/plans/dk-os_v3_architecture_decisions_135f8415.plan.md:142-147`; `packages/database/prisma/schema.prisma:578` | The API modules `workflows`, `routines`, `policy` and `connectors` |
| Workflow `kind: pipeline \| pack` | `schema.prisma:107-111,587`; `apps/api/src/workflows/workflows.service.ts:36`; `workflows.controller.ts:28`; spec `002/spec.md:344,382`; glossary `:55` | A stored, versioned "harness pipeline or pack" (dkify pipeline YAML), dispatched to E2B. D6 plan `:147` names packs `ops`, `gtm`, `cf` running as `system` Workflows |
| Policy packs | `schema.prisma:776` (`PolicyPack`); `apps/api/src/policy/packs/pack.schema.json:3` (`dkos.policy-pack.v1`); `evaluator.ts:180` (`config/policy-packs/`); port manifest `:169` (from `.dk/packs/gladys/`) | YAML rule sets that gate connector writes. These are not dkify packs |
| Connectors | `schema.prisma:796`; `apps/api/src/connectors/connectors.service.ts:1` ("connector registry") | Plane, HubSpot and GitHub, each with a field-authority map. **This is v3's "plugin" concept (an external-system integration) under another name** |
| PluginRelease / Rollout / CompatibilityEvidence | `schema.prisma:213-219` (`PluginClient`: cursor-claude-cowork, codex, claude-desktop, dkify), `:887-935`; `api-v1.md:206-210` (`/v1/plugin-releases`); `packages/auth/src/scopes.ts:35`; MCP `release.json:110,355-478` (`dk_plugins_compatibility`, `plugin.validate/publish/revoke`); `bundles.json:56-60`; D7 plan `:165` | Signed **agent-client packages** generated from the MCP `tools.json`. It includes a dkify `connect mcp` descriptor (`research.md:260`) |
| Capability registry | MCP `packages/contracts/mcp/release.json` (`dk_capabilities_list`); port manifest `:66` | The MCP operations registry. It is not a catalog of extensions |
| dkify as "harness" | glossary `:19` ("OSS CLI and local harness"); `stack.md:30`; spec US-11 `:261` | dkify itself |
| "per-harness" client setup | port manifest `:168`; D6b plan `:156` (`connect mcp --harness …`) | "Harness" means an **agent runtime** (Cursor, Codex, …) |

## Vocabulary conflicts vs v3

| v3 term | DK-OS meaning | Conflict |
|---|---|---|
| plugin (external-system integration, from a marketplace) | agent-client package (`PluginRelease`, `schema.prisma:887`); DK-OS's integrations are **Connectors** | **High.** Same word for a different thing. DK-OS "Connector" is closest to v3 "plugin" |
| harness (app-specific agent tooling, `harness/<name>/`) | (a) the API gateway (glossary `:28`, D015); (b) dkify itself (glossary `:19`); (c) an agent runtime (port manifest `:168`, `--harness`) | **High.** Three meanings, none of them v3's |
| pack (deprecated) | Workflow `kind=pack` (`schema.prisma:109`) and policy packs (`PolicyPack`) | **Medium.** A Workflow `kind=pack` breaks when dkify packs go away. Policy packs are DK-OS-local and fine, but confusing |
| `dk.plugin.registration.v1` | dropped (port manifest `:68`) | **None.** The two sides are aligned |
| marketplace | none | **None** |

## Contracts consumed (vendored at dkify `8b2f369`, `packages/contracts/dkify/dkify-pin.json`)

| Contract | Consumer | Changed by the split? |
|---|---|---|
| `dk.run.sync.v2` | `apps/api/src/runs/run-sync.*`, `features.service.ts` | No, unless dkify adds a `plugins`/`harnesses` inventory field. There is no `packs` field today (grep empty) |
| `dk.graph.v1`, `dk.stage-status.v1` | nested in run sync (`features.service.ts`) | No |
| `dk.execution.v2` (+ `event`/`result`), `DK_EVENTS_URL`/`DK_RESULT_URL` | `packages/sandbox/src/e2b-provider.ts:33-36`, `env.ts`, `apps/api/src/workers/run-executor.ts`, `infra/e2b/shim/ingest_shim.py` | **Possibly.** A pack/harness Workflow has to tell the sandbox which plugin or harness to resolve. The request would need source/lock data (or pre-baked content), and `env.ts` needs an allowlist for private-marketplace credentials. The E2B images (`infra/e2b/*/e2b.Dockerfile:23-28`) install only the dkify wheel. No packs are baked in |
| `dk.routing.v1`, `dk.mesh.v1`, `dk.findings.v1`, `dk.task-sequence.v2` | routing-policy controller, etc. | No |
| `dk.plugin.registration.v1`, `dk.pack.v1` | not consumed | Not affected |
| Org config (dkify #419), agent inbox (#420) | filed only (`.dk/plans/2026-09-24-v3-supervisor-log.md:311`; dk-os #11 central config) | **Opportunity.** The central config (layered, org-lockable, signed ETag) is the natural carrier for an org's allowed marketplace sources and pins |

## DK-OS's own dkify install

- `.dk/config.yaml`: `version: 2.5.1`, `profile: dev`, `packs: []`. `.dk/packs/` is empty, and every owner in `.dk/manifest.json` is `core` (172 entries). The repo does not depend on packs, so deprecating them has no effect on the repo itself.
- The runners are the E2B templates `dkos-standard` and `dkos-system`. They take the dkify wheel at a pinned SHA plus `runner-pin`, with no packs. When plugins and harnesses arrive:
  - Either the sandbox fetches from git marketplaces at run time, which needs network access and private credentials,
  - or DK-OS resolves the lock server-side and ships the content in the execution request or workspace.

## Recommendations

**DK-OS should change:**
1. Rename Workflow `kind: pack` to `harness` (or `plugin` where it fits), or add a source/lock ref to `WorkflowVersion.definition`. Pin by `dkify.lock` digest.
2. Rename `PluginRelease` to `ClientRelease` or `AgentClientRelease`, or at least add a glossary entry, so it can't be mistaken for a dkify plugin.
3. Define "harness" once in `glossary.md`. Use "gateway" for the API and "agent runtime" for Cursor, Codex and the like. The `[NORET]` gate can enforce this.
4. Decide how a plugin relates to a Connector. Either a dkify plugin declares the Connector it needs, or Connectors are delivered as plugins.

**dkify must keep stable:**
- the v2 execution, run-sync, graph and stage-status schemas;
- the `DK_EVENTS_URL`/`DK_RESULT_URL` shim contract and `runner-pin`;
- the pipeline YAML that `WorkflowVersion.definition` stores;
- `dkify connect mcp` (PluginClient `dkify`).

Any change to the plugin/harness inventory should be an **additive** optional field in `dk.run.sync.v2`, or a new v3 schema, never a mutation of the existing one.

**Should DK-OS be the org registry?** Not yet. Git marketplaces with `dkify.lock` stay the source of truth. DK-OS should **mirror and govern**:
- an org allowlist and pins delivered through central config (#419/dk-os #11);
- inventory reported through run sync;
- policy gates, which DK-OS already has in Policy and Connectors.

A DK-OS-hosted catalog would bring back the registry that V3 deliberately dropped (port manifest `:68`). It also conflicts with the proposal's leak rule, which says customer-scoped sources are never exported.

## Questions for the owner

1. Should DK-OS Workflows `kind=pack` (ops, gtm, cf) become dkify harnesses or plugins? Who owns their source repos?
2. Is a DK-OS Connector the same thing as a dkify plugin, or its server-side twin?
3. May sandboxes fetch private marketplaces, or must DK-OS pre-resolve content? This affects the credentials in the env allowlist.
4. Should #419's central config carry marketplace sources and pins, making it org-lockable?
5. Should `PluginRelease` be renamed now, before 3.0 GA, to free up the word "plugin"?
