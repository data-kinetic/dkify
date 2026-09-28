# Schema Contract: lock (`dk.lock.v1`) and the manifest's rendered-from record

## Purpose

`.dk/dkify.lock` is the committed pin for every installed marketplace entry: what the project
asked for. The manifest's `sources` record is what is on disk. When the two differ, a
re-render is required (FR-023, Clarification Q2).

## Storage

- **Backend**: JSON files in the consuming repo, both committed
- **Location**: `.dk/dkify.lock`, `.dk/manifest.json` (`sources` key)
- **Lifecycle**: rewritten by `plugin add/update/remove` only; `upgrade` never edits the lock
- **Projected schema**: `schemas/dk.lock.v1.json`, generated from `dkify.marketplace.lock`

## Lock fields

| Field | Type | Required | Constraints | Description |
|-------|------|----------|-------------|-------------|
| `schema` | string | yes | const `dk.lock.v1` | |
| `entries` | object | yes | keys are entry names, sorted on write | |
| `entries.<n>.kind` | string | yes | `plugin` (3.2) | |
| `entries.<n>.source` | string | yes | a configured source location, verbatim | |
| `entries.<n>.ref` | string | yes | `<n>--v<version>` | requested tag |
| `entries.<n>.version` | string | yes | semver, equals the `ref` suffix | for readable diffs |
| `entries.<n>.sha` | string | yes | `^[0-9a-f]{40}([0-9a-f]{24})?$` | resolved commit; authoritative |
| `entries.<n>.content_hash` | string | yes | `^sha256:[0-9a-f]{64}$` | data-model §10 |

Serialised as `json.dumps(obj, indent=2, sort_keys=True) + "\n"`, with no timestamp (the same
rule as `manifest.json`, `scaffold/manifest.py:_serialize`).

## Manifest `sources` record

| Field | Type | Description |
|---|---|---|
| `sources.<owner>.ref` | string | ref rendered from |
| `sources.<owner>.sha` | string | SHA rendered from |
| `sources.<owner>.content_hash` | string | content hash rendered from |
| `sources.<owner>.source` | string | the source location rendered from, verbatim (as in the lock) |
| `sources.<owner>.visibility` | `public \| private` | from the index at that SHA |
| `sources.<owner>.scope` | string \| null | from the index at that SHA |
| `sources.<owner>.requires_env` | string[] | env-var names from `plugin.yaml` at that SHA (names only) |
| `sources.<owner>.requires_mcp_servers` | string[] | MCP server names from `plugin.yaml` at that SHA |

`manifest.json` `schema` is `2` when `sources` is non-empty, else `1` (research R10).

## Invariants

- **One row per entry.** The lock, the manifest's `sources` and the owner's rows agree after
  every successful `add`/`update`/`remove`. Each of these commands writes the lock, the
  manifest and the files in one transaction (plan §"Transactional install").
- **The lock is intent.** Offline `upgrade --check` decides as follows:

| lock row | `sources[owner]` | disk vs manifest hashes | result |
|---|---|---|---|
| = | = | all match | Up to date (no network) |
| = | = | a row edited | LOCAL, drift exit |
| ≠ (SHA or hash) | any | any | **re-render required**. With source access: fetch, verify, report UPDATE. Without it: FR-012 error, never "Up to date" |
| absent | present | any | re-render required (the owner is orphaned; `plugin remove` is the fix) |
| present | absent | any | re-render required (never rendered) |

- **Fetch check (FR-022).** A fetched `sha` must equal the lock's `sha`, and the recomputed
  content hash must equal `content_hash`. A mismatch raises `IntegrityError("tag moved" | "content changed")`,
  and nothing is written.

## Migration Notes

- New file. A project with no plugins has no `.dk/dkify.lock`. `init` does not create one, and
  `upgrade` does not either. Saving a lock with no entries (the last `plugin remove`)
  deletes the file rather than writing `entries: {}` (T005).
- `.dk/dkify.lock` is added to the scaffold's list of committed dkify files (not `.gitignore`d).

## Tags

`[NOLOG]`, `[VERSN]`, `[IDMPT]`
