# Plugins, marketplaces and harness building: what v3 carries forward

Research for Plan Lazarus (dkify-v3). Read-only survey of `~/Code/dkify` at `278cdc29` (main) plus open PR #504 (016 Stage 2), 2026-09-28.

**Owner ruling that frames this document:** plugins and app-harness building stay in dkify, as designed in `_research/unify/plugins-and-app-harnesses.md` (proposal v3, approved 2026-09-25) and `_research/unify/dkify-field-guide.md`. This overrides Lazarus §4.1, which marks "plugin, marketplace, lock" as **deferred**. Section 4 below reconciles the two: it keeps the owner's requirements and cuts the parts that exist only because 3.x had to coexist with packs, Carbon and frozen wire contracts.

Sources read in full: both `_research/unify` documents; `.dk/plans/2026-09-27-plugin-harness-split.md`; D027 and D028 in `.dk/memory/decisions.md`; all six schemas; 015 contracts and amendments; 016 spec (FRs, decision log, clarifications), plan (transaction, offline check, stages, rollback), research R1–R11, data-model §7 and §10, every 016 contract; stage-status for both specs; `docs/user-guide/harnesses.md`; `docs/releases-3.1.md`; `notes.md`; `gh pr view/diff 504`; `src/dkify/app_harness/validate.py`, `command_registry.py`, `marketplace/hashing.py`, `packs/__init__.py` (`pack new`).

---

## 0. Status on the ground

| Piece | Spec | State |
|---|---|---|
| Repo-local app harness (`harness/<name>/`, `app:` owner, render to claude/codex/goose, context section, `harness verify`, `[NOHRN]`) | 015 | **Complete on main** (#486, #488, #493, #496, #499, #502). Ships as 3.1 (not yet tagged; first rc will be `3.1.0rc1`). |
| Command registry, dashed IDs `<name>-<verb>`, dotted pack IDs migrated | 015 / D028 | **On main.** |
| Marketplace formats: `dk.marketplace.v1`, `dk.plugin.v1`, `dk.lock.v1`, `content_hash`, manifest `sources` record + schema 2, `manifest.save` guard, `marketplace.sources` config key | 016 S1 | **On main** (#497). The 016 stage-status file still says "not opened"; it is stale. `notes.md` and git log confirm the merge. |
| `sources.py`, hardened `git.py`, `cache.py`, `resolve.py`, fixture marketplaces | 016 S2 | **PR #504 open**, approved, held for the release. 6863 tests pass. An independent security review's findings are fixed in it. |
| `plugin add/list` + transactional install | 016 S3 | Planned |
| `plugin update/remove`, offline `upgrade --check`, doctor DK057–DK064, `check` | 016 S4 | Planned |
| Plugin runtime venv in cache + `plugin exec` | 016 S5 | Planned |
| Leak rule on every outbound path, `[NOLEAK]` | 016 S6 | Planned |
| `marketplace validate` MK001–MK015 | 016 S7 | Planned |
| Retire `connectors` pack; hubspot/google pilots; docs; 3.2 notes | 016 S8 (+X1 cross-repo) | Planned |
| Plane as a plugin; generated `.claude-plugin/marketplace.json` | 3.3 (#441) | Not specced |
| Marketplace harnesses (`harness add/update/eject`, `harness:` owner), customer scope, packs → private marketplace harnesses | 3.4 (#442/#443) | Not specced |
| `pack add` removed | 4.0 | Registered deprecation |

Live repos: `data-kinetic/dkify-marketplace-private` (the only default source) and `data-kinetic/dkify-plugins` (public, empty index, not configured by default). Both hold `marketplace.yaml` with `entries: []`.

Code size today: `app_harness/` 1,289 lines, `marketplace/` 848 on main plus 1,046 in #504, `command_registry.py` 393. `test_marketplace_git.py` alone is 890 lines.

---

## 1. Formats to carry into v3 verbatim

These are wire and file contracts that other repos (dk-data, both marketplace repos, the Stryker repos) already write or will write. Keep the schema IDs and field names byte-for-byte, so a harness or marketplace authored against 3.x validates under v3 unchanged. The v3 validator can be stdlib-only (see §4.6). The JSON Schema files are projections; the authoritative checks were Python.

### 1.1 Common grammars (identical across all schemas)

- **Slug** (harness name, plugin name, entry name, verb, marketplace name): `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`. Every pattern ends with `$(?!\n)`, which blocks a trailing-newline bypass of Python's `$`. Keep this detail.
- **Reserved:** `dk`, anything matching `^dk(-|$)`, every core verb (the `<verb>` of each `dk-<verb>`, so bare `plan` keeps meaning `dk-plan`). For **harness** names, also the plugin names `plane`, `hubspot`, `google`, `slack`, `plaid` (`RESERVED_PLUGIN_NAMES`).
- **Command ID:** `<name>-<verb>`, dashed, never dotted, at most **64 chars** (`MAX_COMMAND_ID`). It is the same string in the manifest, the ledger, the context block, verify output, the render path, frontmatter `name`, and what the user types (`/dataset-onboard` in claude and goose, `$dataset-onboard` in codex). Rationale (D028): Codex `$` mentions stop at a dot, goose reads `.onboard` as an extension, and Agent Skills forbids dots in `name`.
- **Namespace overlap (015 A003):** two owners' namespaces must be disjoint on a **dash prefix**, independent of registration order. A new owner is refused if its namespace equals another owner's ID, if another owner's ID starts with `<namespace>-`, or if one of its IDs starts with `<other-namespace>-`. So `ci-tools` is refused while `ci` exists, and `data` and `data-set` cannot coexist. `data` and `dataset` are fine. Every refusal names both owners. The motivating bug: harness `data` + verb `set-onboard` and harness `data-set` + verb `onboard` both spell `data-set-onboard`, and 016 T015 must also test plugin `foo`/verb `bar-baz` against plugin `foo-bar`/verb `baz`.
- **Semver:** `^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z-]+(\.[0-9A-Za-z-]+)*)?$`. The harness schema's version regex also admits `+build`; the marketplace/plugin/lock ones do not. **Unify on the stricter one in v3**, since a `+` cannot appear in a git tag used as `<name>--v<semver>` without trouble.
- **Relative path inside an entry:** refuse `^/`, any `..` segment, backslash, and `.`/empty itself. Regex: `(^/|(^|/)\.\.(/|$)|\\|^(\.?/)*\.?$)`. After resolving, the path must still lie inside the entry. Refuse symlinks.

### 1.2 `harness.yaml` (`dk.app-harness.v1`)

At `harness/<name>/harness.yaml`. Discovery: a direct child of `harness/` at the repo root that contains `harness.yaml`. An empty directory (for example an uninitialised submodule) is not a harness.

```yaml
$schema: https://schemas.datakinetic.com/dkify/dk.app-harness.v1.json   # optional, ignored
name: dataset                 # == directory name; slug; not reserved
version: 0.1.0                # semver
requires:                     # required; only these two keys
  dkify: ">=3.1.0rc1,<4"      # PEP 440 specifier set; enforced
  plugins: []                 # optional string[]; shape-checked, not resolved in 3.1
cli:                          # optional; both keys required if present
  command: ["uv", "run", "dataset"]      # argv, subprocess only, never imported
  contract: dk.app-harness-cli.v1        # const
skills:                       # required, minItems 1 (A004: zero skills = invalid)
  - verb: onboard             # slug, unique in harness -> ID dataset-onboard
    source: skills/onboard/SKILL.md      # relative, inside harness, must exist
    lane: mid                 # RESERVED (#431): accepted, ignored
rules: RULES.md               # optional; linked (never copied) from the context block
gates: []                     # optional string[]; accepted, not executed in 3.1
worktree_setup: []            # RESERVED (#424): accepted, ignored
```

`additionalProperties: false` at every level. All errors are reported, never just the first. An invalid harness blocks `init`, `upgrade` and `upgrade --check` before any write, for every owner.

**SKILL.md:** YAML frontmatter with a non-empty string `description`. Every other frontmatter key is ignored, only the body is rendered, and sibling files in `skills/<verb>/` are not rendered. The description may not contain a `dk:generated` marker. `<!--` and `-->` in a description or rules path are written as HTML entities, so app text can never split the generated block.

Note the asymmetry: `harness.yaml` has no `schema:` discriminator (it uses the optional `$schema` URL), while `marketplace.yaml`, `plugin.yaml` and the lock each carry `schema: <const>`. Keep v1 as it is. If v3 ever needs a v2, add `schema: dk.app-harness.v2` then.

### 1.3 Harness CLI contract (`dk.app-harness-cli.v1`)

`<cli.command...> --describe --json` prints on stdout:

```json
{"contract": "dk.app-harness-cli.v1",
 "commands": [{"name": "catalog lint", "description": "optional"}, {"name": "onboard"}]}
```

- `contract` is a const. `commands` is required and may be empty. `name` is space-separated words, each `^[a-z][a-z0-9-]*$`. Unknown keys at either level are allowed and ignored.
- **Exit codes:** 0 success, 1 the operation failed, 2 usage error, 3 unmet precondition or environment problem.
- **Invocation by verify:** `subprocess.run(argv + ["--describe","--json"], cwd=repo_root, stdin=DEVNULL, timeout=60)`. Environment is the caller's minus dkify's own venv: drop `VIRTUAL_ENV` when it points at dkify's venv and remove that venv's `bin` from `PATH`. Verify is the **only** caller. Rendering never runs the CLI and never imports app code.
- **How a skill "names" a CLI command (the token matcher):** tokenize the body (frontmatter excluded) on whitespace, strip surrounding `` ` " ' ``. An invocation is `cli.command` as consecutive tokens. The word run is the following tokens matching `^[a-z][a-z0-9-]*$`, up to the first that does not. An empty run names nothing, so `uv run dataset --help` is fine. Otherwise the named command is the **longest** described `name` whose words prefix the run. With none, fail with `skill <verb>: "<word run>"`. So `` `uv run dataset catalog lint ds1` `` names `catalog lint`.

### 1.4 `marketplace.yaml` (`dk.marketplace.v1`)

```yaml
schema: dk.marketplace.v1
name: dkify-marketplace-private        # slug
visibility: private                    # public | private — applies to EVERY entry
scope: customer:stryker                # optional; ^customer:<slug>$; only when private; null/absent on public
description: free text                 # optional
entries:                               # required; may be empty; names unique
  - name: hubspot                      # slug, not ^dk(-|$); = command namespace
    kind: plugin                       # plugin | harness
    path: plugins/hubspot              # relative, safe (§1.1)
    version: 1.0.0                     # current released version; tag hubspot--v1.0.0 must exist
    requires: {dkify: ">=3.2,<4"}      # exactly {dkify}
    description: HubSpot CRM through the HubSpot Agent CLI   # one line, non-blank
```

`additionalProperties: false` at the top, on each entry and on `requires`. An entry-level `visibility` or `scope` is refused (FR-002): **visibility belongs to the source, never the entry**. The index carries no SHA. Published tags are the record.

Repo layout: `marketplace.yaml`, `plugins/<name>/`, `harnesses/<name>/`, and later the generated `.claude-plugin/marketplace.json` and `.agents/plugins/marketplace.json`.

### 1.5 `plugin.yaml` (`dk.plugin.v1`)

```yaml
schema: dk.plugin.v1
name: hubspot                   # == index entry name; slug; not ^dk(-|$)
version: 1.0.0                  # == index version at the tag
description: HubSpot CRM through the HubSpot Agent CLI
requires:
  dkify: ">=3.2,<4"             # PEP 440; checked at add, update, doctor
  env: [HUBSPOT_SERVICE_KEY]    # NAMES only, ^[A-Z][A-Z0-9_]*$
  mcp_servers: []               # agent MCP config keys; doctor reports missing ones
commands:                       # minItems 1; verb unique
  - verb: setup                 # -> hubspot-setup
    description: Install and sanity-check the HubSpot Agent CLI, then authenticate.
    body: commands/setup.md     # relative .md inside the entry
config: [config/hubspot.example.yaml]   # *.example.yaml, seeded to .dk/plugins/<name>/ without ".example"
runtime:                        # optional
  path: runtime                 # dir with pyproject.toml inside the entry
  entry: dk-hubspot             # console script `dkify plugin exec` runs
```

`additionalProperties: false` everywhere. **Secret scan:** no string in the manifest or in any `config[]` example may be one the ledger's `redact()` would change. A hit names the key, never the value. Mapping from `dk.pack.v1`: `slug`+`name` become `name`; `summary`+`description` become `description`; top-level `dkify:` becomes `requires.dkify` (now enforced); `commands[].name: x.setup` becomes `verb: setup`; `requires.mcp` becomes `requires.mcp_servers`; `services/consumes/commands` are dropped; `runtime.package/tests` become `runtime.path/entry`; `files.*` becomes `config`.

### 1.6 `.dk/dkify.lock` (`dk.lock.v1`)

```json
{
  "entries": {
    "hubspot": {
      "content_hash": "sha256:<64 hex>",
      "kind": "plugin",
      "ref": "hubspot--v1.0.0",
      "sha": "<40 hex, or 64 for sha256 repos>",
      "source": "data-kinetic/dkify-marketplace-private",
      "version": "1.0.0"
    }
  },
  "schema": "dk.lock.v1"
}
```

- Serialized as `json.dumps(obj, indent=2, sort_keys=True) + "\n"`. No timestamps. Committed beside the manifest.
- `sha` is authoritative. `source` is the configured location verbatim. `ref` = `<name>--v<version>`.
- Entry keys must be slugs and not `^dk(-|$)`.
- The last `remove` **deletes** the file instead of writing `entries: {}`. `init` never creates it.
- `kind` enum is `["plugin"]` in 3.2. **v3 must widen it to `["plugin","harness"]`** (additive; the 3.4 plan needed this anyway).
- Written only by `plugin add/update/remove` (and later `harness add/update/eject`). `upgrade` never edits the lock.

**Content hash (data-model §10, D034), exact bytes:**

```
H = sha256()
for relpath in sorted(files):          # POSIX, relative to entry.path, str sort
    H.update(relpath.utf8 + b"\x00" + len(data).to_bytes(8,"big") + data)
content_hash = "sha256:" + H.hexdigest()
```

Only git modes `100644`/`100755` are included. Symlinks (`120000`) and submodules (`160000`) are refused. Relpaths must be canonical: no NUL, no backslash, no leading `/`, no empty, `.` or `..` segment, no duplicates. The hash is computed from blob bytes (`git cat-file`), never a working-tree checkout, so `core.autocrlf` cannot change it. The 8-byte length exists because without it `a=X, b=Y` and `a="Xb\0Y"` collide.

### 1.7 Manifest "rendered-from" record (`.dk/manifest.json` `sources`, 016 S1)

One record per owner, not per row:

```json
"sources": {"plugin:hubspot": {"ref": "...", "sha": "...", "content_hash": "sha256:...",
  "source": "data-kinetic/dkify-marketplace-private", "visibility": "private", "scope": null,
  "requires_env": ["HUBSPOT_SERVICE_KEY"], "requires_mcp_servers": []}}
```

The rule: **the lock is intent, the manifest is what is on disk.** "Re-render required" means the lock row is absent, or its `(sha, content_hash)` differs from `sources[owner]`, or `sources` has the owner and the lock does not. `visibility`/`scope` are copied from the fetched index at that SHA (never config), which lets the leak rule and doctor run offline. In 3.x the manifest went to `schema: 2` only when `sources` is non-empty (the rollback-floor story). v3 has a new state file (`.dk/.sync.json` per Lazarus) and no 3.x writers to protect, so carry the **fields**, not the schema-2 dance.

### 1.8 Manifest owners

- `core` for dkify's own renders.
- `app:<name>`: repo-local harness. dkify renders **from** app-owned source and never writes under `harness/` (`[NOHRN]`).
- `plugin:<name>`: marketplace plugin, dkify-owned renders.
- `harness:<name>`: marketplace harness, dkify-owned renders of a pinned source, forked only by `eject`.
- `pack:<slug>`: legacy. Not needed in v3.

Owners are **version-free** and matched as exact strings. A versioned owner would strand the previous version's rows after an update. Versions live only in the lock.

### 1.9 `requires.dkify` semantics

- A PEP 440 specifier set, parsed with `packaging.specifiers.SpecifierSet`.
- **Pre-release rule, applied by dkify itself** (`names_prerelease`), not left to `packaging`'s default, which flipped between packaging 25 and 26: *a pre-release of dkify satisfies a range only when some specifier in that range names a pre-release.* So `3.1.0rc1` fails `>=3.1` (rc1 sorts before 3.1) and fails `>=3.0,<4` (names no pre-release), but passes `>=3.1.0rc1,<4`. A specifier whose version does not parse (`===foo`, `==3.*`) names no pre-release.
- Checked at render (init/upgrade/`--check`), verify, add, update and doctor. The error is `requires dkify <range>, but this is dkify <ver>`.
- **v3 stdlib-only note:** `packaging` is a third-party dependency. v3 either vendors a minimal specifier matcher (supporting `>=,<=,>,<,==,!=,~=` and comma-AND, which covers every range in use) or keeps `packaging` as the single allowed dependency. Vendoring is about 80 lines. The pre-release rule must be implemented explicitly either way.
- **v4 → v3 renumbering:** authors currently write `<4`. If the rebuilt tool ships as dkify **4.0**, every existing `requires.dkify: ">=3.x,<4"` would refuse it. Decide the version number before the first marketplace entry is tagged. Either the rebuild keeps the 3.x major, or the v3 check treats `<4` specially (not recommended), or authors are told to widen the range.

### 1.10 Visibility, scope and the leak rule

- `visibility: public|private` per **source**, plus an optional `scope: customer:<slug>`, which is valid only on private. "Customer" is a scope, not a third visibility level. One visibility per repo means git access control is the enforcement, and a mislabelled entry cannot leak.
- Sources are listed in `.dk/config.yaml` `marketplace.sources`. Absent means exactly `[data-kinetic/dkify-marketplace-private]`; explicit `[]` means none. Adding public is one line. `init` writes the default explicitly.
- Auth is the user's own git or `gh` credentials. dkify never stores a token. Missing access is a hard, named error: `needs read access to <source>; run \`gh auth login\``. A source is never skipped silently, even when a later source would match.
- **Leak rule:** content from a private source (any scope) never goes to an outbound destination other than that same source. Provenance is decided **at send time** from the current manifest and lock. A record carries private content if its command resolves to a private-source `plugin:` owner, or if it touches a file owned by one (or under `.dk/plugins/<name>/`). A non-core command that resolves to no installed owner **fails closed** (`source unknown`). A refused record is **withheld** with a named, reported-once refusal (`withheld <record_id> from <destination>: plugin <p> (<reason>)`), counts as handled (cursor advances, never retried), and is never silently dropped or redacted into something that looks complete. The refusal carries only the plugin name and source kind.
- **Public-source validation (FR-028):** refuse customer names in any entry text (list supplied at validate time via `--customer-names <file>`, required for public sources, never committed, and the matched name never echoed), dependencies outside the same source, and references to any private source.
- Known accepted gap (D-016-09): dkify does not detect a *consuming* repo that is itself public.

### 1.11 Tags, immutability, eject

- One tag per entry release: `<name>--v<semver>` (Claude Code's documented convention). Moving one pin never drags in unrelated changes.
- A **published tag is immutable.** `validate` compares local `<name>--v*` tags with `git ls-remote` at `origin` (MK008, skipped with a named notice when there is no origin). It refuses content changed since the current version's tag without a version bump (MK009). Consumers are the backstop: a fetched SHA or content hash that differs from the lock is `IntegrityError("tag moved" | "content changed")`, and nothing is written.
- **Eject** (3.4 design, not built): `dkify harness eject <name>` copies the pinned source into `harness/<name>/` as a repo-local harness, drops the lock row, and switches the owner from `harness:<name>` to `app:<name>`. It is the only way to fork, and it keeps one ownership rule. Customising a marketplace harness otherwise goes through its seeded config, never through edits to rendered files (a local edit is classified LOCAL: kept, reported, and replaced only by `--force` with a backup).

---

## 2. Command surface as designed

Conventions: `--json` on every command, with a `schema` field in every payload. Human error messages are **stems** that tests assert. No message includes a token, config value or git's raw stderr.

### 2.1 Harness

| Command | Status | Behaviour |
|---|---|---|
| `dkify init` / `upgrade` / `upgrade --check` | **Built (015)** | Always include every `harness/*/harness.yaml` (never gated behind `--packs`). Deterministic; running twice changes nothing. Invalid input blocks with every error listed. An edited SKILL.md makes `--check` exit 1 and name the stale renders. |
| `dkify harness verify [NAME] [--json]` | **Built (015)** | Checks a schema/paths/names/collisions, b requires, c renders (disk == recorded hash == fresh render; LOCAL/missing/untracked/orphan fail), d CLI (token matcher against `--describe`), e CI-skip tokens (`[skip ci]`, `[ci skip]`, `[no ci]`, `[skip actions]`, `[actions skip]`, `***NO_CI***`, `skip-checks: true`). No NAME means every harness plus vanished `app:` owners. Writes nothing, and starts no process except `--describe`. **Exit 0** all pass/n/a, **1** any fail, **2** usage (unknown NAME, no `.dk/`, corrupt or future manifest, no supported agent), **3** version-pin guard refused (not verify's own). JSON: `dk.harness-verify.v1`, a local report, not exported. |
| `dkify harness new <name>` | **Does not exist** | Never specced. `dkify pack new <name>` exists but scaffolds into the **wheel's** `templates/packs/`, so it is a dkify-maintainer tool, not an app-author tool. Its one good idea: the skeleton must pass the validator it will be measured against (`assert_valid` before writing). |
| `dkify harness add <name>[@ver]` | Planned 3.4 | Marketplace harness, owner `harness:<name>`, lock row. |
| `dkify harness update <name>[@ver]` | Planned 3.4 | Same flow as plugin update. |
| `dkify harness eject <name>` | Planned 3.4 | See §1.11. |
| `dkify pack eject <slug>` | Proposal v3 §5 (3.5+) | Superseded by D027: packs become **private marketplace harnesses** in 3.4, not ejected into owning repos. |

### 2.2 Plugin (016 `contracts/cli.md`)

Exit codes for `plugin *` and `marketplace *`: **0** success or no-op, **1** any refusal or error, **2** usage (Typer).

- **`dkify plugin add <name>[@<version>] [--source <s>] [--json]`** (S3). Nothing is written until step 8. (1) Load sources. (2) For each source, `ls-remote` plus shallow fetch of the index at HEAD; an unreadable source raises. (3) Not found → `not found in any configured source (searched: …)`; found in two or more → `found in more than one source: …; choose one with --source` (no precedence, D-016-04). (4) `kind: harness` → named refusal. (5) Already locked → no-op, exit 0. (6) `ref = <name>--v<ver>` via `ls-remote`; missing → `no tag <ref> in <source>`. (7) Fetch the SHA, hash it, validate `plugin.yaml`, check `requires.dkify`, register `plugin:<name>` in the registry, and prepare the runtime. (8) Transaction: render every command for every agent, seed config if absent, merge env names into `.env.example`, write the manifest (rows + `sources`), then **the lock last**. JSON: `dk.plugin.result.v1` `{action,name,version,source,ref,sha,content_hash,written,seeded,env_added,kept,removed,noop}`.
- **`dkify plugin update <name>[@ver] [--force] [--rerender] [--json]`** (S4). Same version → no-op. Same ref but different SHA or hash → `tag moved: …`. Otherwise re-plan under `plugin:<name>` through classify/apply: UPDATE for changed rows, LOCAL kept and reported, dropped rows reconciled. `--force` backs up LOCAL rows to `.dk/.upgrade-backup/NNN/`. Seeded config is never touched. `--rerender` re-fetches the current pin and re-renders (the fix after a cold-cache upgrade).
- **`dkify plugin remove <name> [--force] [--json]`** (S4). Refuses when a harness lists the plugin in `requires.plugins`, or when a render was edited (LOCAL), unless `--force` (with a backup). Removes rows, files, the `sources` record, the lock row and the registration. Lists kept project files (`.dk/plugins/<name>/*.yaml`, `.env.example` names).
- **`dkify plugin list [--json]`** (S3). Offline. Name, version, source, short SHA, and state `ok` / `re-render required` / `drift`. JSON: `dk.plugin.list.v1`.
- **`dkify plugin exec <name> [-- args]`** (S5). Runs `runtime.entry` from the plugin's own venv at `<cache>/dkify/plugins/<name>/<sha>/venv`, built with `uv venv` + `uv pip install`. Adds `DK_PROJECT_ROOT` and `DK_PLUGIN_CONFIG=.dk/plugins/<name>/`. Passes the exit code through (`os.execv` on POSIX). Rendered bodies call `dkify plugin exec`, never a cache path, so renders stay machine-independent. It never uses the project venv and never imports plugin code.
- No `plugin verify` (D-016-06). `upgrade --check`, `check` and `doctor` cover it.

### 2.3 Marketplace

- **`dkify marketplace validate [<path>] [--customer-names <file>] [--json]`** (S7). Reports **all** findings. JSON: `dk.marketplace.validate.v1` `{findings:[{code,entry,file,message}]}`.

| Code | Check |
|---|---|
| MK001 | `marketplace.yaml` parses and matches the schema |
| MK002 | an entry carries `visibility`/`scope` |
| MK003 | `scope` on a public source |
| MK004 | entry path missing, or no valid `plugin.yaml`/`harness.yaml` |
| MK005 | `requires.dkify` is not a valid specifier set |
| MK006 | name reserved or not a slug |
| MK007 | current version has no `<name>--v<version>` tag |
| MK008 | a published tag differs locally from `origin` (tag moved) |
| MK009 | content changed since the tag without a version bump |
| MK010 | a secret value in a manifest or config example |
| MK011 | public source: a customer name in entry text (names entry and file only) |
| MK012 | public source: a dependency outside this source |
| MK013 | public source: a reference to a private source |
| MK014 | public source validated without `--customer-names` |
| MK015 | a symlink or submodule inside an entry |

- Proposal v3 also asked validate to check, from 3.2, that "the layout could generate a valid Claude manifest later". No `marketplace new`, `publish`, or catalog-generation command was ever specced. Generation was deferred to 3.3 "once a Claude-only consumer needs direct install".

### 2.4 Changed existing commands (016)

- `upgrade [--check]`: when a plugin owner's lock == `sources[owner]`, classify its rows from disk against recorded hashes **only**, with no network and no cache read. Otherwise `--check` reports `re-render required` (exit 1, never "Up to date"), and a real `upgrade` fetches and verifies. A real upgrade with lock == sources re-renders only if the SHA is already cached; on a cold cache it prints `renders not refreshed … run dkify plugin update <n> --rerender`. This is the one accepted, reported staleness.
- `doctor` DK057–DK064: lock unparseable (057), lock row with no rows or rows with no lock row (058), re-render required (059), missing `requires.env` (060), missing MCP server (061), `requires.dkify` excludes this dkify (062), connectors pack retired (063), malformed or duplicate source (064).
- `check`: lock parses; env and MCP names are read from `manifest.sources` (offline).
- Leak-rule refusals are reported by `runs sync`, `feature publish/sync`, `telemetry flush`, `runs submit`, the worker and execution ingest.

---

## 3. Security and robustness lessons that must survive

Each item was paid for with a bug, a review finding or an owner ruling. v3 should re-derive tests for each (Lazarus D10), not copy the old tests.

### 3.1 git hardening (PR #504 `git.py`, after an independent security review)

1. **One module spawns git**, with a test that asserts no other marketplace module imports `subprocess`. This is what makes "no network" provable.
2. **Environment scrub:** drop repo-local variables (`GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_COMMON_DIR`, `GIT_CONFIG`, `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT` and every `GIT_CONFIG_KEY_*`/`VALUE_*`, `GIT_GRAFT_FILE`, `GIT_NO_REPLACE_OBJECTS`, `GIT_REPLACE_REF_BASE`, `GIT_PREFIX`, `GIT_SHALLOW_FILE`, `GIT_IMPLICIT_WORK_TREE`) and `GIT_ASKPASS`/`SSH_ASKPASS`. Set `GIT_TERMINAL_PROMPT=0`. Keep the user's transport settings (`GIT_SSH*`, proxies, `GIT_CONFIG_GLOBAL`). The bug this fixes: an inherited `GIT_DIR` sent a fetch into the caller's own repo.
3. **Per-invocation config:** `protocol.ext.allow=never`, `core.hooksPath=/dev/null`, `fetch.fsckObjects=true` (rejects `.git`, `..` and duplicate tree entries), `http.lowSpeedLimit=1000` + `http.lowSpeedTime=30`, `gc.auto=0`, `maintenance.auto=false`. Fetch with `--no-recurse-submodules --no-tags --depth 1`.
4. **`--end-of-options`** before every URL and ref, so none can be read as an option. Require git ≥ 2.24.
5. **Grammar before argv:** every SHA (`^[0-9a-f]{40}([0-9a-f]{24})?$`), name and ref (`<slug>--v<semver>`) is validated before it reaches argv. Invalid values raise without quoting the value.
6. **Timeouts that kill the tree:** start git in its own session, and on timeout `killpg` the group so `ssh`/`git-remote-https` are not orphaned. 300 s wall clock behind the low-speed limit.
7. **stderr is classified, never echoed:** auth patterns map to `SourceAccessError` with the fixed remedy, missing-object patterns to not-found, fsck patterns to `IntegrityError`, and anything else to a generic `SourceError` naming only source, operation and exit code. A credential helper can print a URL with a token in it.
8. **Exceptions raised `from None` and outside the `except` block**, so neither `__cause__` nor `__context__` carries a `CalledProcessError`/`TimeoutExpired` holding argv or output (lesson 2026-09-27, "sanitize diagnostics before building an exception chain").
9. **Credentials:** the user's own helpers run first. For `https://github.com/` with `gh` on PATH, append `credential.https://github.com.helper=!gh auth git-credential`, then retry once with the helper list reset to `gh` alone (handles a stale keychain token). Never `http.extraHeader` (token in argv) or an askpass script.
10. **Source string rules (`sources.py`):** `owner/repo` becomes GitHub HTTPS; local paths must start with `./` or `../` (else `fixtures/public` reads as owner/repo), or be absolute or `file://`. Refuse `http://`, `git://`, `ext::`, `fd::`, a leading `-`, userinfo with a password, and any query or fragment (`?access_token=`). A refused location is shown **by position only** (`marketplace.sources[1]`), because it may be a pasted credential. Duplicates are detected on a normalized identity.
11. **Read objects, not a checkout:** bare repo, `ls-tree -r -z --full-tree`, and `cat-file --batch` for blobs. Refuse symlink or submodule modes and any `.git` segment (any case) inside an entry. Messages never quote a path from the fetched tree.
12. **Resolve reads the index at the tag's commit,** not HEAD's. `path` and `kind` for a release come from `marketplace.yaml` at that tag, and the version must match. The review caught resolve reading HEAD's index. A delisted entry stays installable at a version it tagged.

### 3.2 Cache

- `<cache>/dkify/plugins/<name>/<sha>/src/` plus a `content_hash` file and a `<sha>.lock`. `<cache>` is `$DKIFY_CACHE_DIR`, else `$XDG_CACHE_HOME`, else `~/.cache`, and **only if absolute**. Not `~/.dk/` in 3.x, because that directory holds credentials whose mode matters.
- A valid copy is used without locking. Otherwise take a `flock` on `<sha>.lock`, **look again** (another process may have finished), and only then discard and build into `<sha>.tmp-<pid>-<random>` followed by `os.replace`. A killed fetch never leaves a half-populated `<sha>` that is trusted later. `*.tmp-*` directories are never read. (The review found a cache race; this is the fix.)
- **Every use re-hashes** `src/`, and a build is re-hashed from disk after writing. This catches case-folding and Unicode-normalization collisions on macOS (`README.md` vs `readme.md` silently merging). A mismatch is `IntegrityError`, because a commit's content never changes, so the lock is what is wrong.
- No `OSError` escapes; it becomes a path-free `SourceError`.

### 3.3 Rendering and ownership (015)

- **Redact before truncate:** `--describe` stderr (first 20 lines, at most 2,000 chars) and the echoed `contract` value are passed through `redact()` **then** cut, so a token straddling the cut is never printed in part.
- **Hand-made files are never adopted:** an untracked file at an app render path is kept and reported, counts as drift for `--check`, makes `upgrade` exit 1 ("Upgrade incomplete; version pin retained"), and is never recorded by `upgrade --adopt`. It has its own hint (`a file dkify did not write sits where app:<name> renders`). Only `--force` replaces it, after a backup.
- **Edited renders are kept** (LOCAL) and reported; `verify` still fails them. "Generated markers do not authorize deleting local edits": removal is hash-gated per render.
- **Zero-skill harness is invalid and blocks; it never prunes** (A004). The only `app:` owner reconciled with no planned files is one whose `harness.yaml` is gone. "An omitted plan is not a removal plan" (lesson 2026-09-12): owners are only reconciled when their plan is present.
- **Invalid input blocks before any write, for every owner.** While a harness blocks, the context section is empty.
- **`dk:generated` markers in descriptions are refused**, and `<!--`/`-->` are entity-escaped, because otherwise AGENTS.md grew on every refresh.
- **Goose body braces are escaped** (`escape_body_braces=True`), so `{{ table }}` in a foreign body reaches the agent unchanged, while `$ARGUMENTS` still maps.
- **No override layer for app commands:** `.dk/overrides/commands/<app-id>.md` is ignored with a warning.
- **`[NOHRN]`:** the harness tree is hashed before and after `init`, `upgrade`, `--check`, `--force`, `--adopt`, `--packs`, `context refresh` and `harness verify` (40 cases).
- **Verify writes nothing** (tree byte-identical before and after) and starts no process but `--describe`.

### 3.4 State files

- **Manifest save guard:** `manifest.save` refuses a manifest that is newer than this build understands or has an untrusted `sources` row (`ManifestRefused`, exit 1, no traceback, no write). `require_writable` runs before any write. The bug: 3.0.0rc4's `pack add` load-then-save paths ignored `state="future"` and rewrote a schema-2 manifest as schema 1, **losing every row**. The general v3 lesson: any state file with a version field needs a single writer that refuses a future or invalid version, and every load-then-save path must go through it.
- A malformed `sources` row is `invalid` (refuse), never `corrupt` (which would rebuild without it).
- **Transactional install:** compute a `Changeset` first (writes, deletes, manifest, lock), snapshot every touched path, write files, then the manifest, then **the lock last**. On any exception, restore and remove created files. An interrupted apply leaves lock ≠ sources, which `--check` then reports instead of saying "up to date". Access failures must leave the tree byte-identical (SC-004 test compares the tree).
- Lock and manifest are deterministic JSON with no timestamps.

### 3.5 Secrets and outbound

- `[NOLOG]` everywhere: no token in argv, messages, exceptions, the lock, the manifest or renders. There is a sentinel-token argv test. `plugin.yaml` and config examples get the secret scan. Env are **names** only.
- Leak rule: withhold with a named refusal, fail closed on unknown owners, report once, advance the cursor, never redact. `test_every_network_module_is_inventoried` fails when a new outbound module is not classified IN or N/A. **Make this a v3 invariant** even though v3 has fewer outbound paths.
- Frozen wire contracts use `^dk-`; non-core runs (`app-command-local-only`, `plugin-command-local-only`, `unowned-command-local-only`) stay local. v3's DK-OS wire should admit `<name>-<verb>` from day one (the deferred handoff), so this refusal only applies to private and unknown owners.
- Never write `extraKnownMarketplaces` or `enabledPlugins` into `.claude/settings.json` (FR-031), and test that the user's keys survive.

### 3.6 Testing

- Fixture marketplaces are committed plain trees plus a `history.yaml` that a session fixture replays into real git repos (tags at distinct commits). Tests never touch real repos or the network. This is how the public path is "built and proven" without a real public entry.
- "No network" is proven by patching `socket.connect` and the git spawner to fail, with an emptied cache.
- Any command that installs must be run in a test with `HOME`, `GH_TOKEN` and `gh` removed against the public fixture.

---

## 4. Where the design is heavier than needed, and how to simplify

The owner's requirements (from the proposal, D027 and the split plan) are:

- **R1** plugins = external integrations, harnesses = line-of-work tooling;
- **R2** repo-local harnesses next to the app, which dkify renders from and never writes into;
- **R3** marketplaces as git repos, public/private by source, plus customer scope;
- **R4** pinned, immutable, per-entry versions and a committed lock;
- **R5** offline verify in CI;
- **R6** the leak rule;
- **R7** render to every configured agent, with dkify owning the render and the lock;
- **R8** private first, public wired;
- **R9** eject as the only fork;
- **R10** Plane becomes the first real plugin, and packs become harnesses.

Everything below keeps R1–R10.

### 4.1 Unify plugin and harness skill layout (biggest win)

Today a harness declares `skills[].source → SKILL.md` with the description in frontmatter, while a plugin declares `commands[].body → .md` with the description in `plugin.yaml`. They are two shapes for the same thing. v3 should read **one entry layout** for app harnesses, marketplace harnesses and plugins:

```
<entry>/
  harness.yaml | plugin.yaml
  skills/<verb>/SKILL.md        # Agent Skills format, frontmatter description
  RULES.md                      # optional (harness)
  hooks/ agents/ .mcp.json      # optional, native passthrough (later)
```

Keep `dk.plugin.v1`'s `commands[]` readable for compatibility, since the private marketplace has no entries yet. Nothing is published, so this is the cheapest moment to pick one layout. Better, make `commands[]` optional in a `dk.plugin.v1` reader when `skills/` exists. Decide before X1 (hubspot/google) is tagged. The same layout is also the **native Claude/Codex plugin layout** (skills in `skills/<name>/SKILL.md`), which makes §4.2 nearly free.

### 4.2 Generate native catalogs: yes, as a second lane; dkify stays the resolver

The native facts, from Lazarus §12 and `omp.md`:

- Claude reads `.claude-plugin/marketplace.json`.
- Codex reads `.agents/plugins/marketplace.json` and **also** `.claude-plugin/marketplace.json`.
- OMP reads `.omp-plugin/marketplace.json` **or** falls back to `.claude-plugin/marketplace.json`.
- Claude marketplace sources can be relative paths or `github`/`git-subdir` with `ref` + `sha`.

So **one generated `.claude-plugin/marketplace.json` covers all three v3 agents**. Emitting `.agents/plugins/marketplace.json` too is cheap belt-and-braces.

Proposal: `dkify marketplace build` (or `validate --write`) generates both catalogs from `marketplace.yaml`, plus a `.claude-plugin/plugin.json` (and the Codex per-plugin manifest; the exact filename needs L0 verification) inside each entry. For a same-repo entry, the source is relative (`./plugins/hubspot`); cross-repo entries use `{source: github, repo, ref: "<name>--v<ver>", sha}`. CI regenerates, and `validate` fails if the committed catalog differs from the generated one (a drift gate, like `schemas --check`).

**What native install gives:** `/plugin marketplace add data-kinetic/dkify-plugins` works for someone without dkify, private repos work through the user's git credentials or claude.ai org sync, and hooks, agents and MCP come for free.

**What it does not give, which is why dkify stays the resolver (R7):**

- Native plugin skills are namespaced (`/hubspot:setup`), while dkify's ID is `hubspot-setup`. Two spellings of one command.
- Native installs are per user, or per project via `enabledPlugins`, which dkify must not write.
- There is no per-project committed lock with a content hash, no `requires.dkify`, no leak rule and no offline verify.
- Goose and gemini are not covered. The leak rule needs provenance, which a native install does not record.

**Rules to keep both lanes safe:**

1. Customer-scoped sources **never** get a generated catalog (field guide). A catalog makes a private repo trivially installable outside dkify's leak and lock controls.
2. The catalog pins by tag **and** sha, so a native install is as immutable as a dkify pin.
3. `doctor` detects **double-loading**: the same entry installed natively (`~/.claude/plugins/installed_plugins.json`, read-only) and rendered by dkify. Recommend one lane. This is the v4 "native catalogs as a first-class lane" item, made cheap.
4. dkify never writes `extraKnownMarketplaces`/`enabledPlugins`.

This also resolves Lazarus D3 option C ("native plugins only") versus B. Core `dk-*` stays rendered (exact override, exact names), and marketplace entries can be rendered **or** natively installed, with rendering as the default and the only lane for customer scope.

### 4.3 Minimal lock and verify

Keep `dk.lock.v1` as specified; it is already minimal (six fields, sorted, no timestamps). Widen `kind` to include `harness`. Drop:

- the conditional manifest schema-2 mechanism (v3 has a fresh state file);
- DK057–DK064 as eight codes. Fold them into 3 checks: lock parse, lock ↔ rendered-from agreement, and `requires.*` satisfied.

**Minimal verify** = one function used by `dkify verify` (or `harness verify`) and `sync --check`:

1. Parse the lock and the rendered-from record in `.dk/.sync.json`.
2. For each owner: lock `(sha, content_hash)` == rendered-from, else `re-render required`.
3. For each rendered file: disk hash == recorded hash, else LOCAL or missing.
4. `requires.dkify` satisfied, and `requires.env` names present (names only).
5. For `app:` owners only: source hash == recorded source hash (the app source is in the repo), plus the `--describe` check and the CI-skip scan.

No network. No cache. The rendered-from record must carry `visibility`, `scope`, `requires_env` and `requires_mcp_servers` so that the leak rule and doctor stay offline.

If Lazarus D3-B holds (renders gitignored, not committed), step 3 is only meaningful locally, because CI has no renders to hash. CI verify then reduces to: lock parses, lock matches the committed rendered-from record (or, simpler, CI renders from the cache or a fetch and compares with nothing). **Recommendation:** for marketplace entries, the lock *is* the CI artifact. CI checks lock well-formedness and `requires`, and optionally fetches (public sources only, or with a CI token) to verify `content_hash`. For app harnesses, CI renders from the in-repo source and runs checks a–e as today.

### 4.4 Is a per-user cache needed if we fetch at a SHA?

Separate the three consumers of fetched source:

| Consumer | Needs a persistent copy? |
|---|---|
| `add` / `update` (fetch, hash, render, lock) | **No.** Fetch into a temp bare repo, read blobs, render, discard. |
| Re-render without moving the pin (dkify upgraded, renderer changed; or D3-B's `dkify sync --all` re-rendering gitignored renders on every repo) | **Yes**, or every sync hits the network and needs private-repo access. Under D3-B this becomes the common path, not the edge case. |
| `plugin exec` (runtime venv) | **Yes.** The venv is keyed by SHA and must be built from the source. |

So a store is needed. It can be much simpler than #504's `cache.py`:

- **Location:** under the central install, `~/.dk/share/entries/<name>/<sha>/`, which is content-addressed. The 3.x objection to `~/.dk` (credentials live there) is solved by using a subdirectory with normal permissions, or keep `$XDG_CACHE_HOME/dkify`. Either works; pick one rule.
- **Keep:** build into a temp sibling plus `os.replace`, re-hash on use against the lock, refuse symlinks, submodules and `.git`, and the case-fold re-hash after write.
- **Drop:** the `flock` dance can become "build to tmp, `os.replace`, and if the target now exists and hashes right, discard yours". Content addressing makes the loser's work harmless. This keeps correctness and removes the lock file and the double-check.
- **Sparse checkout vs. the current approach:** do **not** switch to `git sparse-checkout`. The current bare fetch at depth 1, followed by `ls-tree` + `cat-file --batch`, is strictly better: no working tree, so no `autocrlf`, no materialized symlinks, no checkout hooks, and it hashes exactly what git stores. One optional optimization is `git fetch --filter=blob:none --depth 1 <sha>` followed by reading only `<entry.path>` blobs (promisor lazy fetch). That saves bandwidth on a large marketplace repo, but it needs server support (GitHub has it) and re-enters the network on `cat-file`. Keep it behind a flag or skip it; marketplace repos are small.

### 4.5 Other cuts

- **Leak rule inventory:** 3.x had eight IN paths (run sync ×2, feature sync, task sync, telemetry, worker, execution ingest, dispatch). v3 per Lazarus has far fewer outbound paths (DK-OS reporting via one client). Keep the *predicate* (`Provenance.classify`), the fail-closed rule, withhold-and-report semantics and the "every network module is inventoried" test. The inventory becomes 1–3 rows.
- **Plugin runtime:** keep subprocess-only execution, the SHA-keyed venv via `uv`, and `plugin exec` indirection (renders stay machine-independent). Defer building runtimes eagerly at `add`; build on first `exec`.
- **Doctor codes:** 3 instead of 8 (§4.3). Keep the stems.
- **MK001–MK015:** keep them all. Validate runs in the marketplace repo's CI, not in consumers, so it costs nothing at runtime, and each code is a real leak or immutability hole. Add MK016: generated catalog out of date.
- **Registry:** keep A003's dash-prefix disjointness. It is small, and it is the only thing that makes `<name>-<verb>` unambiguous. Drop `pack:` owners and dotted-alias resolution (v3 has no packs to migrate).
- **Manifest schema 2 / rollback floor / `ManifestRefused`:** replace with one rule in v3's state writer: "refuse to write a state file whose version is newer than mine". Same protection, no conditional versioning.
- **`requires.plugins` resolution:** 3.1 only shape-checks it. v3 can resolve it as "the named plugin must be in the lock", checked at render and verify, with no auto-install. That is minimal and enough for `plugin remove` refusals.
- **Visibility inference:** keep "from the fetched index, never config". It is one field copy.

### 4.6 Stdlib-only implications

- YAML: `harness.yaml`, `plugin.yaml` and `marketplace.yaml` are YAML. A stdlib-only CLI needs either a tiny YAML-subset reader (these files use maps, lists, scalars and flow `{}`/`[]`) or to accept JSON as well. **Recommend:** a vendored strict YAML subset parser (~200 lines) that refuses anchors, tags and multi-docs. That is also a security win (no `yaml.load` surprises). Keep file names and field names unchanged.
- `packaging.SpecifierSet`: vendor a minimal matcher plus the explicit pre-release rule (§1.9).
- JSON Schema: v3 validates in code (as 3.x did authoritatively). The `schemas/*.json` projections stay published for editors and external CI, generated from the code constants and drift-gated.

---

## 5. Harness building

### 5.1 What exists

- **Format and contracts:** `dk.app-harness.v1`, `dk.app-harness-cli.v1`, published schemas, and the authoring guide `docs/user-guide/harnesses.md` (layout, fields, names, removal, CI snippet `uvx dkify@<pin> harness verify`, pre-release pinning).
- **Rendering:** automatic in `init`/`upgrade`, to claude, codex and goose, with a context section and a RULES.md link.
- **Validation:** `harness verify` a–e, including the `--describe` contract test.
- **Scaffolding:** none for apps. `pack new` scaffolds a wheel pack (maintainer-only) and self-validates the skeleton.
- **Publishing:** none. `marketplace validate` is planned (016 S7). `harness add/update/eject` are planned for 3.4. #136 ("create, import, bundle, publish, run") was **closed as not planned**. The proposal explicitly does not revive org-API publish or bundled Python runtimes; git repos and tags *are* the publish mechanism.

### 5.2 What the owner most likely means

"Harness building must stay in dkify" is best read as: an app team can **author** a harness in their repo with dkify's help (scaffold, validate, test the CLI contract, see it rendered), and a harness can be **promoted** to a marketplace (private or customer-scoped) and pinned elsewhere, as with the Stryker ground-truth harness copied between two repos. It is not a request for #136's bundle/import/org-API model. Evidence: proposal §4b (the Stryker "authored once, pinned in each repo" motivation), D027 (packs → private marketplace harnesses), the field guide's `harness` row (repo-local **or** marketplace), and Lazarus §4.1, which already keeps repo-local harnesses in core. The owner's ruling adds the marketplace half back.

### 5.3 Proposed minimal authoring UX

All commands are offline except `publish`/`add`/`update`, and all have `--json`.

| Command | Does | Notes |
|---|---|---|
| `dkify harness new <name> [--cli "<argv>"] [--verb onboard]` | Writes `harness/<name>/harness.yaml`, `skills/<verb>/SKILL.md` (frontmatter description + body with `## User Input` last), and optionally `RULES.md`. It validates the skeleton before writing (the `pack new` lesson). If `--cli` is given, it also prints a `--describe --json` stub for the app's CLI. | This is the one exception to "dkify never writes under `harness/`": it is a user-invoked authoring command that creates a new directory and refuses if the directory exists. `[NOHRN]` must be re-scoped to "no *sync/render/verify* path writes under `harness/`", and the gate keeps testing those paths. |
| `dkify harness verify [name]` | a–e as today | Unchanged contract and exit codes 0/1/2/3. |
| `dkify harness describe-test <name>` *(optional; or `verify --only cli`)* | Runs only check d, with verbose output. It is the inner loop for a CLI author. | It could be a flag rather than a verb. |
| `dkify marketplace new <dir> --visibility private [--scope customer:<slug>]` | Writes `marketplace.yaml` (`entries: []`), the `plugins/` and `harnesses/` directories, and a CI workflow running `dkify marketplace validate` (plus `--customer-names` wiring for public). | This is what `dkify-plugins` and `dkify-marketplace-private` were created by hand to look like. |
| `dkify marketplace validate [<dir>] [--customer-names f]` | MK001–MK016 | Includes the catalog-drift check. |
| `dkify marketplace build [<dir>]` | Regenerates `.claude-plugin/marketplace.json`, `.agents/plugins/marketplace.json` and per-entry native manifests; refuses on customer scope. | §4.2. |
| `dkify marketplace publish <name> [--bump patch\|minor\|major]` | In a marketplace repo: bump `version` in `marketplace.yaml` and the entry manifest, run validate, commit, create tag `<name>--v<ver>`, and print the `git push` command (or push with `--push`). It refuses when the tag exists, the tree is dirty, or validate fails. | Git is the registry. There is no API. |
| `dkify harness promote <name> --to <marketplace-dir>` | Copies `harness/<name>/` from an app repo into `<marketplace>/harnesses/<name>/` and adds an index entry. It does not touch the app repo. | The reverse of `eject`. It is what the Stryker case needs. Optional for L-phase 1. |
| `dkify harness add/update <name>[@ver]` | Marketplace harness, owner `harness:<name>`, lock row | Same machinery as plugins. |
| `dkify harness eject <name>` | See §1.11 | |

Plugins mirror this: `dkify plugin new <name>` scaffolds a plugin entry inside a marketplace directory (not in an app repo), then `publish`.

---

## 6. Plane as the first plugin, and packs → harnesses

### 6.1 Plane (3.3 in the old plan)

Inventory being moved (split plan): core `dk-plane`, `dk-bind`, `dk-business` (becomes `plane-business`, with `requires.plugins: [hubspot, google, slack]`), the `plane:` config block, `plane-bindings.yaml` and `plane.md` seeds, `templates/scaffold-orchestrate/plane/` (39 files, about 6k vendored lines), `.dk/plane/.venv`, and 21 test files.

**Required for v3 day one:**

- Nothing Plane-specific in core. Lazarus already drops Plane ("it can be a skill or plugin later"). Plane is simply **not ported**, which achieves "Plane leaves core" for free.
- The plugin machinery must be able to carry Plane: skills, a runtime with its own venv via `plugin exec`, config examples, `requires.env` names, and optionally `requires.mcp_servers`.

**Can be deferred:**

- Authoring the `plane` plugin itself (it lives in `dkify-marketplace-private`, not in dkify).
- `plane-business` and the `slack`/`plaid` plugins.
- Writing agents' MCP config (D-016-10 deferred this; the pilots are CLI-based).

**Sequencing caution:** the old plan proved the machinery on `hubspot`/`google` (small, CLI-only) before Plane. Keep that order: the first v3 plugin should be a trivial fixture-sized one (`echo` from the #504 fixtures, then `hubspot`), with Plane second. Projects that use Plane today need a migration note: "`dkify plugin add plane`, and move the `plane:` config block to `.dk/plugins/plane/plane.yaml`".

**DKOSPLAT-60 acceptance for the `plane` plugin** (ported from dkify #501 on `release/3.0`; 2026-09-29):

1. One Plane work item per stage, keyed `stage:<feature>/<n>`, parented to the feature's epic, named `<feature> · Stage <n> — <title>`; re-running push is a no-op (keyed, never matched by title).
2. A merged or closed stage (closure `verified`, or ✅ when dkify is absent) maps to the project's **Verifying** state, else the `dk:verifying` label. Nothing the plugin writes is ever in Plane's `completed` group: the done-guard refuses by state group (falling back to name candidates), raises a typed error naming the validator (DKOSPLAT-57) as the only writer of Done, and issues no HTTP write.
3. Items already Done or Cancelled are never re-stated.
4. `stage_items: create | link-only` comes from the binding config; `link-only` with an unlinked stage makes `push` exit **7** and list the stage as unmapped. A `link` verb adopts a hand-seeded item.
5. No task-level work items.
6. One work item is fetched directly (`GET …/work-items/<id>/`), never by scanning a list.
7. `ref` prints `<PROJECT>-<sequence_id>` from the API; PRs are titled `[<ref>] …`; no cycle is derived from a stage.
8. Stages are read **only** from `dkify --json stage status` (D005): the numbers from `dashboard[]`, then per stage `stage.{number,title,closed,closed_by}` and `tasks[].id`, pinned in core by `tests/unit/test_stage_contract.py`. The plugin derives closure itself from `closed_by` (3.0's `**Closed by**` line: sha on the default branch, CI conclusion): `verified | claimed | unverifiable | contradicted | open`; a contradicted stage is never taken at face value (L042). With dkify absent it falls back to headings and reports `closure_source: mark`. Proof from main before Done is the dk-os validator's (feature 011).

### 6.2 Packs → harnesses

D027 revised the plan: `cf`, `cap`, `gtm`, `pitch`, `ops`, `kw` and `ci` become **marketplace harnesses in the private source** (not ejected into seven owning repos). `connectors` splits into the `hubspot` and `google` plugins. `plaid` splits out of `cf`, and `cf` requires it. The `dataset` harness stays repo-local in dk-data (`app:dataset`).

**Required for v3:**

- No pack mechanism at all (Lazarus has no packs). v3 does not need `pack:` owners, dotted-ID migration, `RETIRED_PACKS` or DK063.
- Marketplace harness install (`harness add`, owner `harness:<name>`, lock `kind: harness`), which is the same code path as plugins with a different owner kind and `harness.yaml` in place of `plugin.yaml`. Building plugin install once and parameterizing it on kind is the cheapest route. Doing plugins without harnesses would leave pack users with no path.
- A one-shot migration for existing 3.x projects with packs installed: report the pack, suggest `dkify harness add <slug>` once it is published, and never delete pack files (D-016-13 policy). That is a `doctor` finding, not an upgrade step.

**Can be deferred:**

- Converting each pack's content into a harness entry. This is authoring work in `dkify-marketplace-private`, one PR per pack, and each can land after v3 cutover. `dk_runtime.connectors` (runtime-base, used by gtm/pitch) moves with them (D-016-11).
- Customer scope in real use (Stryker ground truth to `data-kinetic-projects/stryker-harnesses`). The *format* supports it on day one (`scope` field, leak rule, no catalog generation). The pilot can wait.
- `eject` (small, but no one needs it until a marketplace harness is installed somewhere).
- Signed provenance and sandboxed runtimes (v4 items).

### 6.3 Suggested v3 phasing

1. **Formats + app harness** (in Lazarus core already): the schemas verbatim, registry with A003, `harness verify`, and `harness new`.
2. **Marketplace read path:** sources, git.py (port #504's hardening wholesale; it is the most review-hardened code in the area), content-addressed store, resolve, and `marketplace validate`/`new`/`publish`.
3. **Install:** `plugin add/update/remove/list` and `harness add/update/eject` on one kind-parameterized transaction; the lock; the rendered-from record; offline verify.
4. **Leak predicate** wired to v3's outbound path(s), and `plugin exec`.
5. **Native catalog generation** (`marketplace build`) and the doctor double-load check.
6. Content work outside dkify: hubspot/google, then plane, then the packs as private harnesses, then Stryker in the customer scope.

---

## 7. Open questions for the owner

1. **Version number of the rebuild** vs `requires.dkify: "<4"` already in authors' hands (§1.9).
2. **One skill layout** for plugins and harnesses (`skills/<verb>/SKILL.md`), decided before hubspot/google are tagged (§4.1)?
3. Is **native install** of org-private entries acceptable (it bypasses the lock and leak rule), or should catalogs be generated only for public sources? The field guide says "never for customer scopes"; it is silent on org-private.
4. **`harness new` writes under `harness/`:** accept the `[NOHRN]` re-scope in §5.3?
5. Under Lazarus D3-B (gitignored renders), CI cannot hash marketplace renders. Is "lock + requires + optional fetch-and-hash" enough for CI verify (§4.3)?
6. Codex's per-plugin manifest path (`.codex-plugin/plugin.json`?) and whether Codex honours `sha` pins in a Claude-format catalog: verify in L0.
