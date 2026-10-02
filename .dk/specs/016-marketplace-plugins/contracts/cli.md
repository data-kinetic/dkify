# Contract: CLI surface

dkify has no HTTP API of its own here. The interface is the CLI, following the existing
conventions: Typer sub-apps registered in `dkify.cli`, `--json` through
`dkify.output.emit_json`, with a `schema` field in every JSON payload (stack.md, "CLI shape").

Exit codes: `0` success or no-op; `1` any refusal or error; `2` usage error (Typer's own).

Every error message below is a **stem**. Tests assert the stem, and the text may add context
after it. No message includes a token, a config value or git's raw stderr (`[NOLOG]`,
research R2).

---

## `dkify plugin add <name>[@<version>] [--source <source>] [--json]`

Order of operations. **Nothing is written until step 8.**

1. Load sources (`marketplace.sources`, default per FR-009).
2. For each source: read the index at the default branch's `HEAD` (`git ls-remote` + shallow fetch).
   A source that cannot be read raises `SourceAccessError`, even if a later source would match.
   Sources are never skipped (FR-012).
3. Find `<name>`. None found → `not found in any configured source (searched: <s1>, <s2>)`.
   Found in two or more → `found in more than one source: <s1>, <s2>; choose one with --source`.
4. Entry `kind: harness` → `<name> is a harness; harness entries install with \`dkify harness add\`, which arrives in dkify 3.4`.
5. Already in the lock → no-op, exit 0: `<name> is already installed at <version>; use \`dkify plugin update <name>\``.
6. Resolve `ref` = `<name>--v<version or index version>` with `ls-remote`. Missing →
   `no tag <ref> in <source>`.
7. Fetch the SHA into the cache, compute the content hash, load and validate `plugin.yaml`,
   check `requires.dkify` (`<name> <version> requires dkify <range>; this is <current>`), and
   register owner `plugin:<name>` in the owner registry (DEP-3): `<name>-<verb> collides with <owner>` /
   `the name <name> is reserved` (`dk`, `dk-*` or a core verb such as `plan`).
   Prepare the runtime environment when one is declared.
8. Transaction: render every command for every configured agent under `plugin:<name>`, seed
   config if absent, merge env names into `.env.example`, write the manifest (rows and
   `sources`), then write the lock.

Human output:

```
Installed hubspot 1.0.0 from data-kinetic/dkify-marketplace-private (hubspot--v1.0.0 @ 0123abc)
  commands  hubspot-setup  (claude, codex, goose)
  config    .dk/plugins/hubspot/hubspot.yaml  (seeded)
  env       HUBSPOT_SERVICE_KEY  (added to .env.example)
  runtime   ready
```

`--json` (`dk.plugin.result.v1`):

```json
{"schema": "dk.plugin.result.v1", "action": "add", "name": "hubspot", "version": "1.0.0",
 "source": "data-kinetic/dkify-marketplace-private", "ref": "hubspot--v1.0.0", "sha": "…",
 "content_hash": "sha256:…", "written": ["…"], "seeded": ["…"], "env_added": ["HUBSPOT_SERVICE_KEY"],
 "kept": [], "removed": [], "noop": false}
```

## `dkify plugin update <name>[@<version>] [--force] [--rerender] [--json]`

`--rerender` keeps the current pin, fetches it, checks it against the lock (FR-022) and
re-renders. It is the fix a real `upgrade` suggests when it could not refresh plugin renders
on a cold cache (plan, "Offline `upgrade --check`"). It cannot be combined with `@<version>`.

- Not installed → `<name> is not installed; use \`dkify plugin add <name>\``.
- Target version = `@<version>`, else the index's current version. Equal to the lock's version
  → no-op: `<name> is already at <version>`.
- Same `ref` as the lock but fetched SHA or hash differs → `tag moved: <ref> in <source> no longer matches .dk/dkify.lock`. Nothing is written.
- Otherwise steps 6–8 of `add` with the new ref. The plan is built for owner `plugin:<name>`
  and passed through `refresh.classify`/`apply`. Changed rows become UPDATE, edited rows LOCAL
  (kept and reported), and rows the new version no longer renders are dropped by
  `reconcile_dropped` for that owner (SC-008). `--force` replaces LOCAL rows after backing
  them up to `.dk/.upgrade-backup/NNN/`. Seeded config is never touched.
- `--json`: `dk.plugin.result.v1` with `action: "update"`, plus `from_version`.

## `dkify plugin remove <name> [--force] [--json]`

- Not installed → `<name> is not installed`.
- A harness names it in `requires.plugins` → `<harness> requires <name>; remove it first or pass --force`.
  In 3.2 no marketplace harness can be installed, so this reads the `app:` harness manifests
  that spec 015 introduces (DEP-1).
- Removes each `plugin:<name>` row and its file, the `sources` record, the lock row, and the
  `plugin:<name>` registration in the owner registry (DEP-3). It
  refuses to delete a row whose file was edited (LOCAL) unless `--force`, which backs it up
  first.
- Lists kept project files:

```
Removed hubspot (3 files)
Kept (project-owned — delete by hand if unused):
  .dk/plugins/hubspot/hubspot.yaml
  .env.example: HUBSPOT_SERVICE_KEY
```

## `dkify plugin list [--json]`

Offline. One line per lock row: name, version, source, short SHA, and state (`ok`,
`re-render required`, `drift`). `--json`: `dk.plugin.list.v1`.

## `dkify plugin exec <name> [-- <args>…]`

Runs the plugin's `runtime.entry` from its own environment (research R4). Builds the
environment on a cold cache, which needs source access (FR-026, FR-012). The child process
gets the parent environment plus `DK_PROJECT_ROOT` and `DK_PLUGIN_CONFIG=.dk/plugins/<name>/`.
Its exit code is passed through. It is **not** in dkify's process: `os.execv` on POSIX,
`subprocess.run` + exit on Windows.

## `dkify marketplace validate [<path>] [--customer-names <file>] [--json]`

Runs in a marketplace repo (default `.`). Checks, in order, and reports **all** findings
rather than stopping at the first:

| Code | Check | Source |
|---|---|---|
| `MK001` | `marketplace.yaml` parses and matches `dk.marketplace.v1` | FR-001 |
| `MK002` | entry carries `visibility`/`scope` | FR-002 |
| `MK003` | `scope` on a public source | FR-003 |
| `MK004` | entry path missing or no valid `plugin.yaml`/`harness.yaml` | FR-018 |
| `MK005` | `requires.dkify` not a valid specifier set | FR-018 |
| `MK006` | name reserved (`dk`, `dk-*`) or not a slug | FR-006 |
| `MK007` | current version has no `<name>--v<version>` tag | FR-004 |
| `MK008` | a published tag differs locally from `origin` (tag moved) | FR-004, D-016-05 |
| `MK009` | content changed since the current version's tag without a version bump | FR-018 |
| `MK010` | secret value in a manifest or config example | FR-007 |
| `MK011` | public source: customer name in entry text (names entry + file only) | FR-028 |
| `MK012` | public source: dependency outside this source | FR-028 |
| `MK013` | public source: reference to a private source | FR-028 |
| `MK014` | public source validated without `--customer-names` | FR-028 |
| `MK015` | symlink or submodule inside an entry | data-model §10 |

`MK008` needs `origin`. With no `origin` remote it is skipped with a named notice (`MK008
skipped: no origin remote`), never silently. `--json`: `dk.marketplace.validate.v1` with
`findings: [{code, entry, file, message}]`.

## Changed existing commands

| Command | Change |
|---|---|
| `dkify pack add connectors` | refused: `the connectors pack is retired; use \`dkify plugin add hubspot\` and \`dkify plugin add google\`` |
| `dkify upgrade [--check]` | For each `plugin:<n>` owner whose lock row equals `sources[owner]`, rows are classified from disk against the recorded hash **only**. The source is never needed, because it has not moved, so a cold cache in CI is fine. Owners that differ follow the re-render rules in `dk.lock.v1` §Invariants: a real `upgrade` fetches and re-renders, `--check` reports drift, or the FR-012 error when the source can't be read. A `pack:connectors` owner is reported, never removed. |
| `dkify doctor` | new findings, below |
| `dkify check` | lock parses; every lock row has manifest rows; each plugin's `requires.env` names are set (via `scaffold/env.py`) and each `requires.mcp_servers` name is configured for an agent. Both lists come from `manifest.sources[owner]`, so the check is offline and works on a cold cache |
| `dkify init` | writes `marketplace: {sources: [data-kinetic/dkify-marketplace-private]}` |
| `dkify runs sync`, `feature publish/sync`, `telemetry flush`, `runs submit` | print or JSON-report leak-rule refusals ([leak-rule.md](leak-rule.md)) |

## New doctor findings

The codes follow the existing numbering, with a new block for plugins after DK056, which
`doctor_checks/mesh.py` took for Carbon-era enrollments (#479). T001 renumbered the block from
DK056–DK063 to DK057–DK064. The codes are not part of any wire contract.

| Code | Level | Finding | Remedy |
|---|---|---|---|
| DK057 | error | `.dk/dkify.lock` unparseable or wrong schema | `git checkout .dk/dkify.lock` |
| DK058 | error | lock row with no `plugin:<name>` rows, or rows with no lock row | `dkify plugin update <name>` / `dkify plugin remove <name>` |
| DK059 | warn | lock differs from the rendered-from record (re-render required) | `dkify upgrade` |
| DK060 | warn | plugin `requires.env` name (from `manifest.sources[owner]`) not set | set it in `.env.local` |
| DK061 | warn | plugin `requires.mcp_servers` name (from `manifest.sources[owner]`) not configured for an agent | configure the MCP server |
| DK062 | error | installed plugin's `requires.dkify` excludes this dkify | `dkify plugin update <name>` |
| DK063 | warn | `connectors` pack installed; it is retired | `dkify plugin add hubspot && dkify plugin add google`, then `dkify pack remove connectors` |
| DK064 | error | a configured source string is malformed or duplicated | edit `marketplace.sources` |
