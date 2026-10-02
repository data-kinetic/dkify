# Schema Contract: marketplace index (`dk.marketplace.v1`)

## Purpose

`marketplace.yaml` at the root of a marketplace git repo. It declares the source's visibility
and indexes its entries. dkify reads it and never writes it.

## Storage

- **Backend**: a YAML file in a git repo, read at a resolved commit (`git show <sha>:marketplace.yaml`)
- **Location**: `<marketplace repo>/marketplace.yaml`
- **Lifecycle**: mutable on the marketplace's default branch; each entry version is frozen by its tag
- **Projected schema**: `schemas/dk.marketplace.v1.json`, generated from `dkify.marketplace.index`
  by `python -m dkify.schemas` (drift-gated)

## Fields

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `schema` | string | yes | const `dk.marketplace.v1` | discriminator |
| `name` | string | yes | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` | the marketplace's own name |
| `visibility` | string | yes | `public` \| `private` | applies to every entry (FR-002) |
| `scope` | string | no | `^customer:[a-z][a-z0-9]*(-[a-z0-9]+)*$`; only with `visibility: private` (FR-003) | customer restriction |
| `description` | string | no | | free text |
| `entries` | array | yes | may be empty; `name` unique | the index |
| `entries[].name` | string | yes | slug; not `dk`, not `dk-*` (FR-006) | entry name and command namespace |
| `entries[].kind` | string | yes | `plugin` \| `harness` | harness is validated in 3.2, installed from 3.4 |
| `entries[].path` | string | yes | relative, no `..`, no leading `/` | directory holding the entry |
| `entries[].version` | string | yes | semver | current released version |
| `entries[].requires` | object | yes | exactly `{dkify}` | |
| `entries[].requires.dkify` | string | yes | PEP 440 specifier set | |
| `entries[].description` | string | yes | one line | |

`additionalProperties: false` at the top level, on each entry and on `requires`.

## Example

```yaml
schema: dk.marketplace.v1
name: dkify-marketplace-private
visibility: private
entries:
  - name: hubspot
    kind: plugin
    path: plugins/hubspot
    version: 1.0.0
    requires: {dkify: ">=3.2,<4"}
    description: HubSpot CRM through the HubSpot Agent CLI
```

## Invariants

- Every entry at `version` has a tag `<name>--v<version>` (FR-004). `validate` refuses a
  missing tag.
- A published tag never moves. `validate` compares each local `<name>--v*` tag with the
  commit `git ls-remote` reports for the same tag at `origin`, and refuses any difference.
- Content changed without a version bump is refused. For each entry, `validate` computes the
  content hash of `path` at `HEAD` and at the tag for its current `version`. If they differ,
  `version` must be greater than the version the tag names. A new version must not yet be
  tagged, or its tag must be at `HEAD`.
- An entry-level `visibility` or `scope` is refused, and the message cites FR-002.

## Public-source rules (FR-028)

Applied only when `visibility: public`:

| Refused | Detected by |
|---|---|
| a `scope` | schema (FR-003) |
| entry text containing a listed customer name | every text file under each entry's `path`, plus `description`; case-insensitive whole-word match against `--customer-names <file>` |
| a dependency outside this source | `requires.plugins` (harness) and any `source:` or git URL in `plugin.yaml` that is not this repo |
| a reference to a configured private source | any occurrence of a private source location from the validating project's `marketplace.sources`, or of `data-kinetic/dkify-marketplace-private` |

Missing `--customer-names` for a public source is a named error before any check runs. The
refusal names the entry and the file, never the matched name.

## Migration Notes

- New schema. The two live repos' current indexes (`entries: []`) must validate unchanged.
  T003 holds the schema to that shape with two hand-written fixtures,
  `tests/fixtures/marketplaces/live-private.yaml` and `live-public.yaml` (a leading comment
  block, `schema`, `name`, `visibility`, `entries: []`, no `description`). They mirror the
  live shape as of 2026-09-28 and are not copies: nothing is fetched from either repo.

## Tags

`[NOLOG]`, `[VERSN]`
