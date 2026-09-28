# Plugin vs harness: what goes where

Date: 2026-09-27. Status: **accepted 2026-09-27**, refines [plugins-and-app-harnesses.md](plugins-and-app-harnesses.md) v3 and resolves Q3 of [the close-out plan](2026-09-27-hygiene-closeout-and-3.1-entry.md).

Owner rulings (2026-09-27): Plane is a **plugin**. Plugins and harnesses are **private for now**, but the **public path is wired** so publishing later is a config change, not a build.

## The rule

- **Plugin**: wraps an external system's API, MCP server or CLI and its credentials. It knows nothing about a line of work. Test: *would two unrelated harnesses both want it?*
- **Harness**: agent tooling for an app or a line of work, made of skills, a CLI, gates and rules. It declares the plugins it needs in `requires.plugins`. Test: *does it encode how a job is done?*
- **Core**: the spec pipeline, execution, routing, gates and dkify's own coordination (mesh, Carbon). It stays in the wheel.

A harness can call a public data source directly, such as SEC EDGAR or FDA. That source becomes a plugin only once a second harness needs it or it carries credentials.

## Inventory

### Becomes a plugin

| Plugin | Comes from today | Notes |
|---|---|---|
| `plane` | core `dk-plane`, `dk-bind`, the `plane:` config block, `plane-bindings.yaml`/`plane.md` seeds, `templates/scaffold-orchestrate/plane/` (39 files), `.dk/plane/.venv` | Proposal §4, phase 3.3. `dk-business` (the HubSpot/GitHub/Google/Slack → Plane projector) moves with it as `plane.business`, with `requires.plugins: [hubspot, google, slack]` |
| `hubspot` | `connectors` pack (HubSpot Agent CLI, `HUBSPOT_SERVICE_KEY`); `mcp: [hubspot]` in `ci` and `gtm`; `dk-business` | Pilot plugin (3.2) |
| `google` | `connectors` pack (Gmail via `gog`, `GOG_ACCOUNT`); `mcp: [gmail, gdrive]` in `kw` | Gmail and Drive together, since they share one OAuth account |
| `slack` | `dk-business` Slack I/O | Only when `plane.business` moves |
| `plaid` | the Plaid SDK, Link flow and token store inside the `cf` pack | `cf` keeps close/reconcile/runway logic and requires `plaid` |
| `grafana` *(candidate, not scheduled)* | core `dk-sweep` (Grafana/Loki/Mimir) | Leave in core until a second consumer appears |

### Becomes a harness

| Harness | Comes from | Kind | Private source |
|---|---|---|---|
| `cf` | `cf` pack | marketplace | org-private; requires `plaid` |
| `cap` | `cap` pack | marketplace | org-private |
| `gtm` | `gtm` pack | marketplace | org-private; requires `hubspot` (optional) |
| `pitch` | `pitch` pack | marketplace | org-private |
| `ops` | `ops` pack | marketplace | org-private |
| `kw` | `kw` pack | marketplace | org-private; requires `google` |
| `ci` | `ci` pack | marketplace | org-private (Q-B); requires `hubspot` (optional) |
| `stryker-ground-truth` | copied `HARNESS-PLAN.md` in two Stryker repos | marketplace | `customer:stryker` (3.4) |
| `dataset` | dk-data#371 | **repo-local** `app:dataset` in dk-data | not distributed |

### Stays core

The spec pipeline, from `dk-constitution` through `dk-checklist`, and execution: `dk-implement`, `dk-swarm`, `dk-distribute`, `dk-allocate`, `dk-graph`, `dk-stage` and `dk-conductor`. Also `dk-tag`, `dk-debug`, `dk-nudge`, `dk-mesh` (dkify's own coordination) and `dk-taskstoissues`. GitHub is dkify's home substrate, not a plugin.

`connectors` stops existing as a pack. It splits into `hubspot` and `google` (Q-A).

## Private now, public wired

| Piece | Built now | Used now |
|---|---|---|
| `marketplace.yaml` with `visibility: public\|private` and optional `scope: customer:<slug>` | yes | only `private` |
| Private source `data-kinetic/dkify-marketplace-private` holding `plugins/` and `harnesses/` | yes | yes, the only configured source |
| Public source `data-kinetic/dkify-plugins` | resolver, auth-less fetch path, validation | **created, empty, not configured by default** (Q-C) |
| Source list in `.dk/config.yaml` (`marketplace.sources`) | yes | default is the private source; public is opt-in by adding one line |
| Leak rule: private or customer content never reaches a public artifact, telemetry or Carbon sync | yes, enforced on every outbound path | yes |
| `dkify marketplace validate` (schema, `requires.dkify`, immutable `<name>--v<semver>` tags, leak rule) | yes | runs in the private repo's CI |
| Lock `.dk/dkify.lock` (source, ref, SHA, content hash) and offline `verify` | yes | yes |
| Tests | a **fixture public marketplace** (a local git repo in `tests/fixtures`) exercises resolve, install, verify and every leak refusal | CI proves the public path without a real public repo |
| Publishing an entry publicly | one step: move or copy it to the public source, where `validate` refuses any customer name or private dependency | not done until the owner chooses an entry |

The public path is therefore fully built and tested, and never configured by default.

## Phasing (revised)

| Release | Delivers |
|---|---|
| 3.1 | App harness (#439) unchanged: `dk.app-harness.v1`, `app:` owner, `requires.dkify`, non-`dk-` command IDs, `harness verify`. Pilot: dk-data `dataset`. |
| 3.2 | Marketplace and plugins: the wiring table above, `dkify plugin add/update/remove`, the private source live. Pilots: `hubspot` and `google`, replacing `connectors`. |
| 3.3 | `plane` plugin out of core (with `plane.business`, `slack`); `plaid` split out of `cf`. |
| 3.4 | Marketplace harnesses (`harness add/update/eject`, owner `harness:<name>`) and customer scopes. Domain packs move to the private marketplace as harnesses; Stryker ground truth to `customer:stryker`. |
| 4.0 | `pack add` and the sibling `.dk-<slug>/` layout removed (already registered). |

**Change from v3:** packs become *marketplace* harnesses in the private source in 3.4, instead of being ejected into owning repos in 3.5+. This follows from "keep them private": one private source is simpler than seven owning repos, and `eject` still exists for a repo that wants to fork one. #443 needs this edit (Q-D).

## Decisions (2026-09-27)

- **Q-A.** Accepted: `connectors` becomes the `hubspot` and `google` plugins.
- **Q-B.** `ci` goes in the **org-private** marketplace, not a customer scope.
- **Q-C.** `data-kinetic/dkify-plugins` created now, public and empty (index only).
- **Q-D.** Accepted: packs become private marketplace harnesses in 3.4. #439 and #443 edited; spec 013 amended by A003; project decision D026.
