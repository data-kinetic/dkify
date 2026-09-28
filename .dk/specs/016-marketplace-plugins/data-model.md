# Data model — 016-marketplace-plugins

Every entity the spec names (Key Entities table), with fields, validation rules and state
transitions. Wire and file formats are in [contracts/](contracts/). Python dataclasses are the
source of truth. `python -m dkify.schemas` projects them to `schemas/*.json`, and the drift
gate holds them together (stack.md, "Schemas").

Tags: `[NOLOG]` applies to every entity. No entity has a field that can hold a secret value.
`requires.env` holds names only, and validation refuses a value-shaped string (FR-007).

---

## 1. Marketplace (source)

A git location a project lists in `.dk/config.yaml` → `marketplace.sources`.

| Field | Type | Rule |
|---|---|---|
| `location` | str | `owner/repo` (regex `^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$`) or any git URL or local path. It is stored exactly as the user wrote it and is the source's identity in the lock and in messages. |
| `url` | str (derived) | `owner/repo` → `https://github.com/<owner>/<repo>.git`; anything else unchanged (research R1). Never persisted. |
| `visibility` | `public \| private` (derived) | Read from the fetched index, never from config (FR-010). |
| `scope` | `customer:<slug>` \| null (derived) | Read from the fetched index. |

**Default**: an absent `marketplace.sources` resolves to exactly
`["data-kinetic/dkify-marketplace-private"]` (FR-009, D-016-02). An empty list `[]` is
allowed and means "no sources": `plugin add` then fails with "no marketplace sources
configured".

**Validation**: duplicate locations are a config error, reported by `dkify config validate`
and `doctor` through the registry (`config/registry.py`).

## 2. Marketplace index — `marketplace.yaml`, `dk.marketplace.v1`

| Field | Type | Required | Rule |
|---|---|---|---|
| `schema` | const `dk.marketplace.v1` | yes | |
| `name` | slug | yes | `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` |
| `visibility` | `public \| private` | yes | |
| `scope` | `customer:<slug>` | no | allowed only when `visibility: private` (FR-003) |
| `entries` | list of Entry | yes | may be empty (the live repos today) |
| `description` | str | no | optional; the live indexes carry none (T001, 2026-09-28) |

`additionalProperties: false`. An unknown top-level key is invalid.

Slugs (index, entry and plugin names, verbs; not MCP server names, which follow the agent key grammar) use the harness name grammar
of 015 amendment A001, `app_harness.validate.NAME`: no trailing `-` and no `--`. The `--`
rule is what keeps the release tag `<name>--v<version>` unambiguous (T003).

## 3. Entry

| Field | Type | Required | Rule |
|---|---|---|---|
| `name` | slug | yes | FR-006: `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, not `dk`, not `dk-*`; unique within the index |
| `kind` | `plugin \| harness` | yes | |
| `path` | relative POSIX path | yes | no `..`, no leading `/`; must exist at the tagged commit and hold `plugin.yaml` (kind plugin) or `harness.yaml` (kind harness) |
| `version` | semver | yes | `MAJOR.MINOR.PATCH[-pre]` (research R6) |
| `requires.dkify` | PEP 440 specifier set | yes | parses with `packaging` |
| `description` | str | yes | one line |

`additionalProperties: false`. That is how FR-002 is enforced: an entry carrying
`visibility` or `scope` fails as an unknown property, and the message names FR-002
explicitly ("visibility belongs to the source, not the entry").

## 4. Plugin manifest — `plugin.yaml`, `dk.plugin.v1`

Evolves `dk.pack.v1` (FR-005). A field-by-field mapping is in
[contracts/dk.plugin.v1.md](contracts/dk.plugin.v1.md).

| Field | Type | Required | Rule |
|---|---|---|---|
| `schema` | const `dk.plugin.v1` | yes | |
| `name` | slug | yes | equals the index entry's `name` |
| `version` | semver | yes | equals the index entry's `version` at the tag |
| `description` | str | yes | |
| `requires.dkify` | specifier set | yes | replaces `dk.pack.v1`'s top-level `dkify:` |
| `requires.env` | list of env-var names | no | `^[A-Z][A-Z0-9_]*$` only; any `=` or value-shaped item is refused (FR-007) |
| `requires.mcp_servers` | list of names | no | `^[A-Za-z0-9][A-Za-z0-9_.-]*$`, as agents key MCP servers (`google_workspace`); checked by doctor (D-016-10) |
| `commands[]` | list | yes, ≥1 | `{verb, description, body}`. `verb` is a slug; `body` is a path to a markdown file inside the entry; the rendered ID is `<name>-<verb>` |
| `config[]` | list of paths | no | each ends `.example.yaml`; seeded to `.dk/plugins/<name>/<basename without .example>` |
| `runtime` | object | no | `{path, entry}`: `path` is a directory holding `pyproject.toml`; `entry` is the console script to run (research R4) |

**Secret-value check (FR-007)**: every string in the manifest and in each `config[]` example
is scanned with the same credential-shaped patterns the ledger's `redact()` uses
(`ledger/store.py`). A hit fails validation and names the file and key, never the value.

## 5. Release tag

`<name>--v<version>` → commit. Immutable once published (FR-004). Not persisted by dkify.
It is observed with `git ls-remote --tags`.

## 6. Lock — `.dk/dkify.lock`, `dk.lock.v1`

A committed JSON file beside `.dk/manifest.json`.

```json
{
  "schema": "dk.lock.v1",
  "entries": {
    "hubspot": {
      "kind": "plugin",
      "source": "data-kinetic/dkify-marketplace-private",
      "ref": "hubspot--v1.0.0",
      "version": "1.0.0",
      "sha": "0123456789abcdef0123456789abcdef01234567",
      "content_hash": "sha256:…"
    }
  }
}
```

| Field | Rule |
|---|---|
| `entries` key | the entry name; the map is serialised with sorted keys (deterministic order, FR-021) |
| `kind` | `plugin` in 3.2 (a `harness` row is 3.4) |
| `source` | the source `location`, exactly as configured |
| `ref` | the requested tag |
| `version` | the version the tag names; derived from `ref` and kept for readable diffs |
| `sha` | 40-hex (or 64-hex for SHA-256 repos) commit ID; authoritative |
| `content_hash` | `sha256:<64 hex>` over the entry subtree (§10) |

JSON, not YAML: the lock is machine-written and diffed, and `json.dumps(sort_keys=True, indent=2)`
+ trailing newline matches how `manifest.json` is written (`manifest.py:_serialize`).

**State transitions for one row**

```
(absent) --plugin add--> pinned(ref, sha, hash)
pinned  --plugin update [@v]--> pinned(ref', sha', hash')   # row replaced
pinned  --plugin remove--> (absent)
pinned  --hand edit--> pinned*    # detected: differs from manifest.sources[owner] → re-render required
```

## 7. Manifest row and rendered-from record

Rows are unchanged `Entry` records (`scaffold/manifest.py:60`). Plugin rows carry
`owner: "plugin:<name>"` (FR-020, version-free, exact-string match), `cls: "generated"`,
`agent: <agent id>`, and `source: "plugin:<name>/<command body path>"`.

New, once per owner (research R10):

```json
"sources": {
  "plugin:hubspot": {
    "ref": "hubspot--v1.0.0", "sha": "…", "content_hash": "sha256:…",
    "source": "data-kinetic/dkify-marketplace-private",
    "visibility": "private", "scope": null,
    "requires_env": ["HUBSPOT_SERVICE_KEY"], "requires_mcp_servers": []
  }
}
```

`visibility` and `scope` are copied from the fetched index at the rendered SHA (FR-010). They
are what lets the leak rule decide provenance offline ([contracts/leak-rule.md](contracts/leak-rule.md)).
`requires_env` and `requires_mcp_servers` are copied from `plugin.yaml` at the rendered SHA
(names only, never values). `dkify check` and `dkify doctor` (DK060, DK061) read them here, so
they report missing names offline, on a cold cache and in CI (FR-025).

`schema` is `2` when `sources` is non-empty, else `1`.

**"Re-render required"** for owner `plugin:<n>` ⇔ `lock.entries[n]` is absent, or its
`(sha, content_hash)` ≠ `manifest.sources["plugin:<n>"]`, or `sources` has the owner and the
lock does not (a hand-deleted lock row).

## 8. Plugin environment

| Attribute | Value |
|---|---|
| location | `<cache>/dkify/plugins/<name>/<sha>/` (`src/`, `venv/`) (research R3) |
| key | `(name, sha)` |
| created | lazily, by `plugin add` (prepare step) and by `plugin exec` on a cold cache |
| valid when | `src/` re-hashes to the lock's `content_hash`, and `venv/` exists with the entry script |
| never | inside the project tree, committed, or `.dk/.venv` |

## 9. Outbound refusal

Emitted by `dkify.marketplace.leak.classify` at send time (see
[contracts/leak-rule.md](contracts/leak-rule.md)).

| Field | Type | Rule |
|---|---|---|
| `destination` | str | the outbound path's inventory ID, e.g. `run_sync` |
| `record_id` | str | the record's own ID (a run ID, a task ID, a journal line ID) |
| `plugin` | str | the owning plugin name, or, for a command ID the owner registry does not resolve, the ID itself |
| `source_kind` | `private \| customer \| unknown \| public` | `unknown` = fail closed (FR-027); `public` only for the wire-contract refusal (D035) |
| `reason` | const text | `private source` / `customer-scoped source` / `source unknown` / `plugin-command-local-only` (`command_registry.PLUGIN_COMMAND_LOCAL_ONLY`, registered as `LOCAL_ONLY["plugin"]`, D-016-20) |

It never carries content, config values or secrets. Human output is one line per refusal.
`--json` output adds a `refused: [...]` array to the command's existing JSON.

## 10. Content hash — exact byte layout

```
H = sha256()
for relpath in sorted(files):                      # POSIX paths relative to entry.path, str sort
    data = blob bytes at <sha>:<entry.path>/<relpath>
    H.update(relpath.encode("utf-8") + b"\x00" + len(data).to_bytes(8, "big") + data)
content_hash = "sha256:" + H.hexdigest()
```

Only regular files (git mode `100644`/`100755`) are included; symlinks (`120000`) are refused
at validate and at add, because a symlink in a fetched entry can point outside it.
Submodules (`160000`) are refused the same way.

## 11. Config seed and env names

| Artifact | Owner | Written by | Removed by |
|---|---|---|---|
| `.dk/plugins/<name>/<cfg>.yaml` | project (not in manifest as generated; `cls: seed`) | `plugin add`, only when absent | never (listed by `remove`, D-016-14) |
| `.env.example` lines `NAME=` | project | `plugin add`, only names not already present, under a `# plugin:<name>` comment | never (listed by `remove`) |
