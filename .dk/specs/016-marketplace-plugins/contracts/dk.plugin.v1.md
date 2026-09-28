# Schema Contract: plugin manifest (`dk.plugin.v1`)

## Purpose

`plugin.yaml` at an entry's `path`. It declares what dkify renders, seeds, checks and runs for
one plugin. It evolves `dk.pack.v1` (FR-005).

## Storage

- **Backend**: a YAML file in a marketplace repo, read from the fetched entry in the per-user cache
- **Location**: `<marketplace>/<entry.path>/plugin.yaml`
- **Lifecycle**: frozen per release tag
- **Projected schema**: `schemas/dk.plugin.v1.json`, generated from `dkify.marketplace.plugin`

## Fields

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `schema` | string | yes | const `dk.plugin.v1` | |
| `name` | string | yes | equals the index entry name; FR-006 | |
| `version` | string | yes | semver; equals the index version at the tag | |
| `description` | string | yes | | |
| `requires` | object | yes | keys `dkify`, `env`, `mcp_servers` | |
| `requires.dkify` | string | yes | PEP 440 specifier set | checked at add, update and doctor (DEP-5) |
| `requires.env` | string[] | no | `^[A-Z][A-Z0-9_]*$` | secret **names** (FR-007) |
| `requires.mcp_servers` | string[] | no | `^[A-Za-z0-9][A-Za-z0-9_.-]*$`, the agent config key (`google_workspace`) | doctor reports a missing one (D-016-10) |
| `commands` | array | yes | ≥1; `verb` unique | |
| `commands[].verb` | string | yes | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` | rendered as `<name>-<verb>` |
| `commands[].description` | string | yes | | frontmatter description on every agent target |
| `commands[].body` | string | yes | relative path to a `.md` inside the entry | the canonical command body |
| `config` | string[] | no | relative paths ending `.example.yaml` | seeded to `.dk/plugins/<name>/` |
| `runtime` | object | no | `{path, entry}` | |
| `runtime.path` | string | yes (if runtime) | directory with `pyproject.toml` | |
| `runtime.entry` | string | yes (if runtime) | console-script name declared by that project | what `dkify plugin exec` runs |

`additionalProperties: false` at every level.

## Mapping from `dk.pack.v1`

| `dk.pack.v1` | `dk.plugin.v1` | Note |
|---|---|---|
| `schema: dk.pack.v1` | `schema: dk.plugin.v1` | |
| `slug`, `name` | `name` | one field; the slug is the name |
| `version` | `version` | |
| `dkify: '>=1.0'` | `requires.dkify` | moved; now enforced, not only format-checked |
| `summary`, `description` | `description` | one field |
| `commands[].name: connectors.setup` | `commands[].verb: setup` | the prefix is implied by `name` |
| (body at `commands/<name>.md` by convention) | `commands[].body` | explicit |
| `requires.env` | `requires.env` | |
| `requires.mcp` / `requires.mcp_servers` | `requires.mcp_servers` | one spelling |
| `requires.services`, `requires.consumes`, `requires.commands` | — | dropped: no 3.2 consumer |
| `runtime.package`, `runtime.tests` | `runtime.path`, `runtime.entry` | tests run in the marketplace repo's CI, not in the consumer |
| `files.{seeded,generated,data}` | `config` | a plugin seeds config only |
| `*.example.yaml` at the pack root | `config[]` | explicit list |

## Example (`hubspot`)

```yaml
schema: dk.plugin.v1
name: hubspot
version: 1.0.0
description: HubSpot CRM through the HubSpot Agent CLI
requires:
  dkify: ">=3.2,<4"
  env: [HUBSPOT_SERVICE_KEY]
  mcp_servers: []
commands:
  - verb: setup
    description: Install and sanity-check the HubSpot Agent CLI, then authenticate.
    body: commands/setup.md
config: [config/hubspot.example.yaml]
runtime:
  path: runtime
  entry: dk-hubspot
```

## Invariants

- No string anywhere in the manifest or its `config[]` examples matches a credential pattern
  (FR-007). The check uses the ledger's `redact()` patterns and names the key, never the value.
- Command IDs are `<name>-<verb>`, dashed, never dotted. `name` is registered as owner
  `plugin:<name>` in the owner registry, which refuses `dk`, `dk-*` and core-verb names and any
  collision with core commands, installed packs, other plugins or harnesses (FR-030, DEP-3).
- `commands[].body`, `config[]` and `runtime.path` resolve inside the entry. `..` and symlinks
  are refused.

## Tags

`[NOLOG]`, `[VERSN]`
