# Feature: Marketplaces and plugins (dkify 3.2)

A project installs a versioned integration, such as HubSpot or Google, from a git
marketplace it has access to. dkify pins the integration by commit and renders its commands
for every configured agent. CI verifies the result with no network. Nothing from a private
source ever leaves through telemetry, Carbon sync or a public artifact.

**Implementation home:** dkify (`src/dkify/`, `templates/`, `schemas/`, `tests/`)
**Release:** 3.2
**Date:** 2026-09-27
**Sources:** [plugins-and-app-harnesses.md](../../plans/plugins-and-app-harnesses.md) v3 §2, §4, §4b, §5 (3.2 row);
[2026-09-27-plugin-harness-split.md](../../plans/2026-09-27-plugin-harness-split.md) (accepted, overrides v3);
[013 amendments A003](../013-pack-harness-catalog/amendments.md); `.dk/memory/decisions.md` D027;
issues #443 (3.4, context) and #439 (3.1, spec 015).

---

## Summary

Today every integration ships inside the dkify wheel as a pack. The only integration-shaped
pack is `connectors`, which bundles HubSpot and Gmail. It is versioned with dkify, can't be
private, and runs inside the project's shared `.dk/.venv`.

3.2 replaces that for integrations:

- A **plugin** is a versioned integration with one external system. It knows nothing about
  a line of work.
- A **marketplace** is a git repo that indexes plugins (and, from 3.4, harnesses) under one
  declared visibility.
- dkify resolves a plugin from the marketplaces a project lists, using the user's own
  GitHub credentials. It pins the plugin to a commit in a committed lock file, renders the
  plugin's commands as `<plugin>-<verb>`, and runs the plugin's code in the plugin's own
  pinned environment.

The only default source is `data-kinetic/dkify-marketplace-private`. The public path is
built in full and proven against a fixture marketplace. The pilots are `hubspot` and
`google`, and they retire the `connectors` pack.

## Dependencies on spec 015 (3.1 app harness, #439)

016 cannot be implemented until 015 delivers the following pieces. 016 consumes them and
does not build them:

| # | Piece 015 builds | Why 016 needs it |
|---|---|---|
| DEP-1 | Open manifest owners (`core`, `pack:`, `app:`, and any `<kind>:<name>`) and the keyword-only `reconcile_dropped(…, reconcile_owners=frozenset())`, which reconciles a named owner that is absent from the plan (015 R4, T004) | `plugin:<name>` rows are added, replaced on update and dropped whole on remove by passing `reconcile_owners={"plugin:<name>"}` |
| DEP-2 | `command_names.command_id(value, registry)`: every surface resolves a command ID through the registry and never passes a non-core ID to `normalize_command`. Writers (`runtime.invoke`, hosted dispatch, config writes) refuse an unknown ID before any side effect; readers keep an unknown stored ID verbatim. App runs are withheld from `dk.run.sync.*` and telemetry export and refused by hosted dispatch and `execution/contract._admit` under the named refusal `APP_COMMAND_LOCAL_ONLY = "app-command-local-only"`, registered as `LOCAL_ONLY["app"]` in `command_registry.py` (015 ledger contract, FR-029) | plugin commands are `<plugin>-<verb>` (`hubspot-setup`). They use the same withhold and refuse edges, under a sibling refusal, `PLUGIN_COMMAND_LOCAL_ONLY` and `LOCAL_ONLY["plugin"]` (D-016-20) |
| DEP-3 | `command_registry.py`: `Owner(kind, name)` with open kinds (3.1 registers `core`, `pack`, `app`); `Registry.build(project_root)`; `Registry.register(owner, ids, aliases=())`, which refuses a namespace or ID another owner holds; and `Registry.resolve(value) -> Resolution(id, owner, via)`, resolving in the order core forms (`dk-plan`, `dk.plan`, `plan`), then exact registered ID, then pack alias, then `unknown`. Reserved names (015 `app_harness/validate.reserved_reason(name, verbs)` and `RESERVED_PLUGIN_NAMES`; there is no single `RESERVED` constant): `dk`, `dk-*`, every core verb, and `plane`, `hubspot`, `google`, `slack`, `plaid` as harness names | 016 registers each installed plugin as `Owner("plugin", <name>)` with its dashed IDs and no aliases. `Registry.build` gains that one source (installed plugins, read offline from `manifest.sources`); resolution does not change. Removal needs no unregister call: a removed plugin is simply absent from the next build. The leak rule attributes a command ID to its plugin through `resolve` |
| DEP-4 | Rendering an out-of-wheel body through the existing `INTEGRATIONS[agent]().render_command(command_id, description, body)`, with goose's `escape_body_braces=True` keyword (015 R13, D032), which escapes the body's braces and keeps `$ARGUMENTS` | plugin commands render for claude, codex and goose. A plugin body is not dkify's text either, so goose renders it with `escape_body_braces=True` |
| DEP-5 | The `requires.dkify` check in `app_harness/validate.py`: `SpecifierSet(spec).contains(Version(__version__))` with packaging's default pre-release handling (015 R-requires, T005) | plugins declare `requires.dkify` and are checked by the same function |

If 015 lands a piece in a different shape, 016's plan adapts to it. 016 does not fork a
second mechanism.

## Non-goals

- **3.1 app harness (spec 015, #439):** `dk.app-harness.v1`, the `app:` owner,
  `harness verify`. These are dependencies here (see above), not deliverables.
- **3.3:** the `plane`, `slack` and `plaid` plugins; Plane leaving core; a generated
  `.claude-plugin/marketplace.json`.
- **3.4:** marketplace harnesses (`harness:` owner, `harness add/update/eject`), customer
  sources in real use, and domain packs moving to the private marketplace.
- **4.0:** removing `pack add` and the sibling `.dk-<slug>/` layout.
- Changing the frozen contracts `dk.execution.v2`, `dk.run.sync.v2` and `dk.routing.v1`.
- Writing `extraKnownMarketplaces` or `enabledPlugins` into `.claude/settings.json`, now or
  later.
- Storing, caching or brokering any GitHub token.
- Sending plugin registrations to any control plane. DK-OS v3 supersedes Carbon's
  `/orgs/:orgId/plugins` store, and registration is a DK-OS handoff deferred until after 016
  (see D-016-12 and D-016-19).

---

## User Scenarios & Testing

### US1: Install a plugin from the private marketplace (P1)

**As a** developer on a dkify project, **I want to** run `dkify plugin add hubspot`, **so
that** every agent I use gets the HubSpot commands, pinned to an exact version my teammates
will reproduce.

```gherkin
Given a project whose marketplace sources are the default (data-kinetic/dkify-marketplace-private)
And the user's GitHub credentials can read that repo
And its index lists hubspot at version 1.0.0 with tag hubspot--v1.0.0
When the user runs `dkify plugin add hubspot`
Then hubspot's commands are rendered as hubspot-<verb> (for example hubspot-setup) for every configured agent target
And every rendered file is recorded in .dk/manifest.json under owner "plugin:hubspot"
And .dk/dkify.lock gains one row: source, ref hubspot--v1.0.0, the resolved commit SHA, a content hash
And the plugin's example config is seeded into the project, and existing project config is left untouched
And the plugin's required secret NAMES are added to .env.example, with no values
And the plugin's runtime is prepared in its own environment pinned to that SHA, not .dk/.venv
```

```gherkin
Given the same project
When the user runs `dkify plugin add hubspot@0.9.0`
Then the tag hubspot--v0.9.0 is resolved, pinned and recorded instead
```

**Edge cases:**
- The name is not in any configured source: a named error lists the sources searched.
- Two configured sources both hold the name: a named error names both, and the user
  chooses with `--source`.
- The plugin's `requires.dkify` excludes the running dkify: a named error, and nothing is
  written.
- The plugin's name or a command collides with core, an installed pack, another plugin or
  a harness, or the name is `dk` or starts with `dk-`: a named error, and nothing is
  written.
- The index version has no matching `<name>--v<version>` tag: a named error.
- The plugin is already installed: a no-op that points at `dkify plugin update`.

### US2: CI verifies installed plugins offline (P1)

**As a** maintainer, **I want** `dkify upgrade --check` to verify plugin files in CI, where
there are no private-repo credentials, **so that** CI stays green and honest without
network access.

```gherkin
Given a committed project with hubspot installed and .dk/dkify.lock unchanged
And no network and no GitHub credentials
When CI runs `dkify upgrade --check`
Then plugin files are checked against their manifest hashes
And no network access is attempted
And the result is "Up to date" when nothing drifted
```

```gherkin
Given a rendered hubspot command edited by hand
When `dkify upgrade --check` runs
Then the file is reported as a local edit (LOCAL), and the exit status signals drift
```

```gherkin
Given .dk/dkify.lock pins hubspot to a different SHA than the one the manifest was rendered from
When `dkify upgrade --check` runs without access to the source
Then it fails with a named error saying a re-render needs read access to the source
And it does not report "Up to date"
```

### US3: Private content never leaves through an outbound path (P1)

**As the** owner of a private marketplace, **I want** every outbound path to refuse
content from a private source, **so that** installing a private plugin can never leak it to
telemetry, Carbon, or a public artifact.

```gherkin
Given hubspot installed from a private source
And a run of hubspot-setup recorded in the local ledger
When run sync, operational sync, feature sync, task sync or the telemetry journal would send that record outbound
Then the record is withheld
And the sync reports a named refusal that gives the record and the reason (private source)
And the rest of the batch is sent as usual
```

```gherkin
Given a plugin installed from a public source
When the same outbound paths run
Then a record from a core command that touched the plugin's files is sent as usual
And a record of the plugin's own command (for example `hubspot-setup`) is withheld with the
  named refusal `plugin-command-local-only`, which is distinct from a leak-rule refusal,
  because the frozen wire contracts admit only `dk-` command IDs (D035, D-016-20)
```

**Edge cases:**
- A record from a core command that touched a file owned by a private plugin is withheld
  the same way.
- The refusal message names the plugin and its source kind. It never includes the
  plugin's content, config values or secrets.

### US4: Missing access is a named hard error (P1)

**As a** user without access to a source, **I want** a message that tells me exactly
what to do, **so that** a silent skip never leaves me with half an install.

```gherkin
Given the user's GitHub credentials cannot read data-kinetic/dkify-marketplace-private
When the user runs `dkify plugin add hubspot`
Then dkify exits non-zero with: "needs read access to data-kinetic/dkify-marketplace-private; run `gh auth login`"
And nothing in the project is changed
And no token value appears in the output, logs or files
```

### US5: Update and remove a plugin (P2)

```gherkin
Given hubspot 1.0.0 installed and the index now lists 1.1.0
When the user runs `dkify plugin update hubspot`
Then the source is fetched at hubspot--v1.1.0, its content hash is recorded, and the lock row is replaced
And plugin:hubspot rows that 1.1.0 no longer renders are removed, changed rows are re-rendered, and new rows are added
And a hand-edited rendered file is kept and reported as LOCAL unless --force, which replaces it and keeps a backup
And project-owned config is never overwritten
```

```gherkin
Given hubspot installed
When the user runs `dkify plugin remove hubspot`
Then every plugin:hubspot manifest row and its file is removed, along with its lock row
And project-owned config and .env.example entries are left in place and listed in the output
```

**Edge cases:**
- `update` when already at the latest version: a no-op that says so.
- `remove` while an installed harness names the plugin in `requires.plugins`: refused with
  the harness named, unless `--force`.
- `update` where the fetched content does not match the lock's hash for an unchanged ref:
  a named "tag moved" error, and nothing is written.

### US6: A marketplace author validates a source (P2)

**As the** maintainer of a marketplace repo, **I want** `dkify marketplace validate` in
that repo's CI, **so that** a broken, retagged or leaking entry never merges.

```gherkin
Given a marketplace repo
When CI runs `dkify marketplace validate`
Then it checks the index against dk.marketplace.v1
And every entry's path exists and holds a valid manifest for its kind
And every entry's requires.dkify is a valid range
And every published <name>--v<semver> tag still points at the commit it was published at
And an entry whose content changed since its current version's tag, without a version bump, is refused
```

```gherkin
Given a source whose index says visibility: public
When validate runs with the customer-name list supplied
Then any entry text that mentions a listed customer name is refused
And any dependency that resolves outside this public source is refused
And a scope on a public source is refused
```

### US7: The public path works, proven by a fixture (P2)

```gherkin
Given a fixture public marketplace (a local git repo under tests/fixtures)
And a project with that source added as one line in marketplace.sources
When the user installs, verifies, updates and removes a plugin from it without credentials
Then every step succeeds without auth
And core-command records that touched the plugin's files flow through the outbound paths
And the plugin's own command records get the named refusal `plugin-command-local-only`, not a leak refusal (D035)
```

### US8: hubspot and google replace connectors (P2)

```gherkin
Given dkify 3.2
When a user runs `dkify pack add connectors`
Then a named error says connectors is retired and gives `dkify plugin add hubspot` and `dkify plugin add google`
```

```gherkin
Given a project that installed the connectors pack before 3.2
When it runs `dkify upgrade`
Then its connectors files are kept, not deleted
And upgrade and doctor report the retirement and the replacement commands
```

### US9: Harness entries are recognised but not installed (P3)

```gherkin
Given a source whose index lists an entry of kind harness
When `dkify marketplace validate` runs
Then the harness entry is validated like any other entry
When the user runs `dkify plugin add <that name>`
Then a named error says harness entries install with `dkify harness add`, which arrives in dkify 3.4
```

---

## Requirements

### Functional Requirements

**Marketplace index (`dk.marketplace.v1`)**

- **FR-001**: dkify defines and publishes the `dk.marketplace.v1` schema for a
  marketplace's `marketplace.yaml`. Its fields are `schema`, `name`,
  `visibility: public|private`, an optional `scope: customer:<slug>`, and `entries[]`, each
  with `name`, `kind: plugin|harness`, `path`, `version` (semver), `requires.dkify` and
  `description`. The two live repos' current indexes (with empty `entries`) validate
  unchanged.
- **FR-002**: Visibility and scope are properties of the source only. An entry that carries
  its own visibility or scope field is invalid.
- **FR-003**: A `scope` is valid only when `visibility` is `private`.
- **FR-004**: Every entry is released as an immutable git tag `<name>--v<version>` in its
  marketplace repo.

**Plugin manifest (`plugin.yaml`)**

- **FR-005**: dkify defines the plugin manifest (`dk.plugin.v1`), which evolves
  `dk.pack.v1`. Its fields are `name`, `version`, `requires.dkify` (replacing the old
  top-level `dkify:`), commands (each a verb rendered as `<name>-<verb>`),
  `requires.env` (secret names only), `requires.mcp_servers` (names), config examples
  (`*.example.yaml`) and an optional runtime declaration.
- **FR-006**: A plugin name is a lowercase slug. The name `dk`, any name starting with
  `dk-`, and any name equal to a core verb (`plan`, `specify`, …) are refused through the
  owner registry (DEP-3).
- **FR-007**: A plugin manifest that contains a secret value, not just its name, fails
  validation.

**Sources and configuration**

- **FR-008**: A project lists its marketplaces in `.dk/config.yaml` under
  `marketplace.sources`. Each entry is a GitHub `owner/repo` or any other git location,
  including a local path, which tests use.
- **FR-009**: When `marketplace.sources` is absent, the sources are exactly
  `[data-kinetic/dkify-marketplace-private]`. `dkify init` writes that default explicitly.
  Adding the public source is one added line.
- **FR-010**: dkify reads a source's visibility and scope from its fetched index, never
  from the project's config.

**Auth**

- **FR-011**: dkify reads sources with the user's existing git and GitHub credentials
  (`gh auth` or `GH_TOKEN`). It never stores, caches, copies or logs a token. A public
  source resolves with no credentials.
- **FR-012**: When a source cannot be read, the command fails with a named error that
  gives the repo and the remedy, for example `needs read access to
  data-kinetic/dkify-marketplace-private; run \`gh auth login\``. It changes nothing in the
  project. A source is never skipped silently.

**Commands**

- **FR-013**: `dkify plugin add <name>[@<version>] [--source <source>]` resolves the entry.
  It refuses entries of kind `harness` with a named error that points to 3.4. It checks
  `requires.dkify` and the owner registry (DEP-3), then fetches the tag and records its commit SHA
  and a content hash. It renders every command for every configured agent target under
  manifest owner `plugin:<name>`, seeds config examples, adds required env names to
  `.env.example`, prepares the runtime, and writes the lock row. Any failure leaves the
  project unchanged.
- **FR-014**: With no version given, `add` installs the version the source's index lists.
- **FR-015**: A name found in more than one configured source is refused until `--source`
  picks one.
- **FR-016**: `dkify plugin update <name> [@<version>]` moves the pin, fetches and checks
  the new content, and re-renders. Rows the new version no longer renders are dropped, and
  local edits follow the existing upgrade policy (LOCAL kept and reported; `--force`
  replaces with a backup). Project-owned config is never overwritten.
- **FR-017**: `dkify plugin remove <name>` removes every `plugin:<name>` manifest row, the
  file behind each row, and the lock row. It leaves project-owned config and `.env.example`
  entries in place and lists them. It refuses to delete a rendered file that was edited
  locally (classified LOCAL) unless `--force`, which backs the file up first. It refuses when
  an installed harness names the plugin in `requires.plugins`, unless `--force`.
- **FR-018**: `dkify marketplace validate [<path>]` validates a marketplace repo against
  FR-001–FR-007. For FR-004 it checks tag immutability against the tags published at the
  remote, including content changed without a version bump. For a public source it also applies FR-028.
- **FR-019**: Every command in FR-013–FR-018 supports `--json` output in line with dkify's
  existing command conventions.

**Manifest, lock and verification**

- **FR-020**: Plugin manifest owners are version-free: `plugin:<name>`, matched as exact
  strings. A version never appears in an owner.
- **FR-021**: `.dk/dkify.lock` is a committed file beside `.dk/manifest.json`, with schema
  `dk.lock.v1`. It has one row per installed entry: `source`, requested `ref` (tag),
  resolved commit SHA (authoritative) and a content hash of the entry's files at that SHA.
  Its row order is deterministic. The content hash is `sha256:<hex>` over the entry's
  `path` subtree at the SHA: each file contributes its POSIX relative path, a NUL byte, the
  8-byte big-endian length of its bytes and its raw bytes, in sorted path order. It does not
  depend on git's object format or on checkout line-ending settings (Clarification Q1; the
  length field was added at planning, D034, because without it two different trees can
  serialise to the same bytes).
- **FR-022**: Every fetch checks the fetched entry against the lock's SHA and content hash.
  A mismatch is a named error, and nothing is written.
- **FR-023**: `dkify upgrade --check` compares the files on disk for plugin rows against
  their manifest hashes and never touches the network when the lock and sources are
  unchanged since the last render. `.dk/manifest.json` records, once per `plugin:<name>`
  owner (not per row), the lock SHA and content hash that owner was rendered from. A
  difference between that record and the lock row is what "re-render required" means
  (Clarification Q2). The owner string itself stays version-free (FR-020).
- **FR-024**: When a re-render is required (after `update`, or `--check` after a pin or
  source change), dkify first fetches the pinned SHA and checks its content hash. If it
  cannot, it fails with FR-012's error and never reports "Up to date".
- **FR-025**: `dkify doctor` and `dkify check` include plugin rows, the lock and each
  plugin's declared `requires.env` and `requires.mcp_servers`, reporting missing ones
  offline. `plugin add` and `plugin update` copy both name lists from `plugin.yaml` into the
  manifest's per-owner `sources` entry, so these checks read the manifest and need neither
  the network nor the per-user cache (a fresh clone or CI works).

**Runtime**

- **FR-026**: A plugin's code runs by subprocess, or as an MCP server, from an environment
  that belongs to that plugin alone and is pinned to its lock SHA. It never runs in
  `.dk/.venv` and is never imported into dkify's process. The environment is rebuilt
  whenever the pin changes. Fetched plugin source and its environment live in a per-user
  cache outside the project (`<user cache>/dkify/plugins/<name>/<sha>/`), never in the
  project tree and never committed. A fresh clone rebuilds them on first use, which needs
  read access to the source; without it the command fails with FR-012's error
  (Clarification Q3).

**Leak rule**

- **FR-027**: Content from a private source (any scope) never goes to an outbound
  destination other than that same source. The destinations cover every outbound path in
  dkify, including run sync, operational sync, feature sync, task sync, the control-plane
  client and the telemetry journal. The plan inventories them from the code. A record
  carries private content when it comes from a command owned by a private-source plugin,
  or touches a file owned by one. Such a record is withheld, with an explicit named refusal
  in the command's output (human and `--json`). It is never dropped silently and never
  redacted into something that looks complete. Provenance is decided at send time from the
  current manifest and lock. A record whose command ID is neither core (`dk-*`, or a legacy `dk.*` ID that the frozen contracts still
  admit) nor resolved by the
  owner registry to an installed owner (for example, a plugin since removed) is withheld
  too, with the reason "source unknown" (fail closed). A
  withheld record counts as handled: the sync cursor moves past it, it is never sent
  later, and it is reported once, in the run that withheld it (Clarification Q4).
- **FR-028**: `marketplace validate` refuses these in a public source:
  - any entry text containing a name from the customer-name list, which is supplied at
    validate time and never committed to the public repo;
  - any dependency that resolves outside the same public source;
  - any reference to a configured private source.

  Validating a public source without the customer-name list is a named error. The list is
  given as `--customer-names <file>`, one name per line, with blank lines and `#` comments
  ignored. A match is case-insensitive and whole-word. The refusal names the entry and the
  file, but does not echo the matched customer name into CI logs (Clarification Q5).
- **FR-029**: A test exists for every outbound path in FR-027, proving that a
  private-source record is refused and a public-source record passes. In 3.2 the passing
  public-source record is a core-command record that touched the public plugin's files; a
  public plugin's own command record gets D035's wire-contract refusal.

**Namespace, rendering and agent settings**

- **FR-030**: A plugin's command IDs are `<plugin>-<verb>` (for example `hubspot-setup`),
  rendered for every configured agent target (claude, codex, goose). The ID uses a dash,
  never a dot, wherever it is stored or shown: rendered files, the manifest, the ledger,
  refusals and CLI output. The owner registry (DEP-3) resolves the ID to its plugin and
  refuses collisions with core commands, core verbs, installed packs, other plugins and
  harnesses.
- **FR-031**: dkify never writes `extraKnownMarketplaces` or `enabledPlugins` in
  `.claude/settings.json`. A test proves that keys the user set there are left intact.

**Pilots and retirement**

- **FR-032**: `hubspot` (HubSpot Agent CLI, `HUBSPOT_SERVICE_KEY`) and `google` (Gmail and
  Drive through `gog`, `GOG_ACCOUNT`) are authored as plugins for
  `data-kinetic/dkify-marketplace-private`. Each carries the matching half of the
  `connectors` pack's setup command, runtime and tests, and each is released at `1.0.0`.
- **FR-033**: `templates/packs/connectors/` leaves the wheel. `dkify pack add connectors`
  fails with a named error that gives the two replacement commands. A project that already
  has the connectors pack keeps its files, and `upgrade` and `doctor` report the
  retirement.
- **FR-034**: dkify's test suite exercises marketplaces only through fixture git repos
  under `tests/fixtures`, with at least one public and one private fixture. It never uses
  the real marketplace repos.

**Secrets**

- **FR-035** `[NOLOG]`: No token, secret value or credential appears in any log, error,
  lock, manifest, telemetry record or rendered file that a plugin command writes.

### Key Entities

| Entity | Description | Key attributes |
|---|---|---|
| Marketplace (source) | A git repo that indexes entries under one visibility | location, `name`, `visibility`, optional `scope` |
| Marketplace index | `marketplace.yaml`, `dk.marketplace.v1` | `schema`, `name`, `visibility`, `scope`, `entries[]` |
| Entry | One plugin or harness in an index | `name`, `kind`, `path`, `version`, `requires.dkify`, `description` |
| Plugin manifest | `plugin.yaml`, `dk.plugin.v1` | `name`, `version`, `requires.{dkify,env,mcp_servers}`, commands, config examples, runtime |
| Release tag | Immutable git tag per entry version | `<name>--v<semver>` → commit |
| Lock row | One pinned entry in `.dk/dkify.lock` (`dk.lock.v1`) | `source`, `ref`, commit SHA, content hash |
| Manifest row | One rendered file dkify owns | path, hash, owner `plugin:<name>` |
| Plugin environment | The isolated runtime for one plugin at one SHA | plugin name, SHA |
| Outbound refusal | The report that a record was withheld under the leak rule | destination, record id, plugin, source kind |

---

## Success Criteria

- **SC-001**: On a machine with read access, installing a plugin from the private source
  and then running `dkify upgrade --check` takes two commands, and the check reads "Up to
  date".
- **SC-002**: `dkify upgrade --check` on a project with installed plugins and an
  unchanged lock makes zero network calls. A test asserts this with networking disabled.
- **SC-003**: For every outbound path in the plan's inventory, a test shows a
  private-source record refused with a named message and a public-source record sent (in 3.2,
  a core-command record touching the public plugin's files; FR-029, D035): 100%
  of inventoried paths are covered.
- **SC-004**: Every access failure leaves the project unchanged. A test compares the tree
  before and after and finds zero differences, and the message names the repo and the
  remedy.
- **SC-005**: The full plugin lifecycle (add, verify, update, remove) passes against the
  fixture public marketplace with no credentials configured.
- **SC-006**: Adding the public source to a project is a one-line change to
  `.dk/config.yaml`.
- **SC-007**: `marketplace validate` refuses each defect class in a seeded fixture: a
  moved tag, content changed without a version bump, a public scope, a customer name in a
  public source, a private dependency in a public source, and an entry-level visibility
  field.
- **SC-008**: After `plugin update`, no manifest rows are left behind for files the new
  version no longer renders.
- **SC-009**: No file in `templates/packs/connectors/` ships in the 3.2 wheel, and
  `pack add connectors` names both replacements.
- **SC-010**: The drift check (`python -m dkify.schemas --check`) passes with the new
  schemas projected, and the frozen contracts `dk.execution.v2`, `dk.run.sync.v2` and
  `dk.routing.v1` are byte-identical to 3.0.0rc2.
- **SC-011**: A search of the test run's logs and of every file dkify wrote finds no token
  value.

## Assumptions

- A marketplace's declared `visibility` matches its GitHub visibility. The index is the
  authority dkify acts on. A private repo mislabelled `public` would have its content
  treated as public, and git access control plus review of the index are the guard.
- The consuming repo's own visibility is the user's responsibility. dkify does not check
  whether a project that pins a private plugin is itself a public repo. This is a known
  gap for the owner to review (D-016-09).
- Plugin runtimes need nothing new from users beyond what the `connectors` runtime needs
  today (`uv` and the external CLIs `hubspot` and `gog`).
- `dk_runtime.connectors` (in `templates/scaffold-runtime-base/`, imported by the `gtm`
  and `pitch` packs) is a different thing from the `connectors` **pack**. It stays until
  those packs become harnesses in 3.4 (D-016-11).
- Spec 015 lands DEP-1 to DEP-5 before 016's implementation starts.
- Both live marketplace repos keep the layout their READMEs describe (`marketplace.yaml`,
  `plugins/<name>/`, `harnesses/<name>/`).

## Decision log

Each decision was made under the brief's policy (the simplest option consistent with the
owner's rulings) and is recorded here for owner review.

| ID | Decision | Rationale |
|---|---|---|
| D-016-01 | The plugin manifest's schema ID is `dk.plugin.v1`, and the lock's is `dk.lock.v1`. | `dk.plugin.registration.v1` already exists for a different thing (control-plane registration). A distinct ID avoids confusing the two. |
| D-016-02 | An absent `marketplace.sources` means the single private default. `init` writes the default and `upgrade` adds nothing. | This honours "private first" without a config migration for existing projects, and a pure `--check` stays pure. |
| D-016-03 | A source is `owner/repo` or any git location, including a local path. | Tests need local fixture repos (the owner's ruling), and one resolver serves both. |
| D-016-04 | A name found in two sources is an error until `--source` picks one. There is no precedence order. | An implicit precedence could silently resolve a private name from the wrong source. |
| D-016-05 | Tag immutability is enforced two ways: `validate` compares local tags with the tags published at the remote and refuses content changed without a version bump; consumers refuse a SHA or hash mismatch against the lock. | The index carries no SHA (it follows the live draft), so the remote's published tags are the record. The lock is the backstop the proposal names. |
| D-016-06 | There is no separate `plugin verify` command. `upgrade --check`, `check` and `doctor` cover plugin rows. | "Plugin verification" in the brief is the offline hash check, and a second verb for the same check is duplication. |
| D-016-07 | The leak rule withholds each private record with a named, reported refusal. It does not fail the whole sync batch and does not redact. | Every 3.2 user's default source is private. Failing the batch would break sync for everyone. Redaction is silent filtering in disguise. A per-record named refusal is explicit and keeps the rest of the sync working. |
| D-016-08 | A public source's customer-name check takes a list supplied at validate time, and the list is required. | Committing the list to a public repo would itself leak customer names, and a check with no list can't prove anything. |
| D-016-09 | dkify does not detect whether a consuming repo is public. | This is outside the ruling's named outbound paths (telemetry, Carbon, marketplace builds and exports), and detecting it needs a network call that would break offline verify. It is recorded as a gap for the owner. |
| D-016-10 | `requires.mcp_servers` is declared and checked (`doctor` reports a missing one). 3.2 does not write agents' MCP configuration. | Both pilots are CLI-based. Writing MCP config into every agent is a surface with no 3.2 consumer. |
| D-016-11 | Retiring the `connectors` pack does not touch `dk_runtime.connectors` in the runtime base. | The brief listed gtm's import of `dk_runtime.connectors` as a connectors-pack dependency. The code shows that it comes from `templates/scaffold-runtime-base/`, not the pack. It moves with gtm and pitch in 3.4. |
| D-016-12 | `dk.plugin.registration.v1` is unchanged in 3.2, and dkify adds no registration sender. | No code path sends registrations today (only `plugins.py` and the schema projection reference it). Leaving it alone keeps 3.2 single-repo. Realigning its visibility to A003's model is the DK-OS handoff below, deferred until after 016. |
| D-016-13 | Existing `connectors` installs are kept and reported on upgrade, never deleted. The user removes them with `pack remove connectors`. | `upgrade` never silently replaces user work. |
| D-016-14 | `plugin remove` leaves project-owned config and `.env.example` entries in place and lists them. | Those are user files, and deleting them could lose secrets wiring. |
| D-016-15 | Names starting with `dk-`, and names equal to a core verb, are refused along with `dk`. | `dk-*` is core's command space (`normalize_command`). A `dk-foo` plugin would render `dk-foo-verb`, which reads as core, and a plugin named `plan` would shadow a core verb. The owner registry enforces both (DEP-3, owner ruling 2026-09-27). |
| D-016-16 | `hubspot` and `google` start at version `1.0.0`. | They carry forward `connectors` 1.0.0 behaviour unchanged. |
| D-016-17 | Project-owned plugin config is seeded under `.dk/plugins/<name>/`, mirroring `.dk/packs/<slug>/`. | This follows an existing layout and keeps plugins separate from the retiring pack tree. |
| D-016-18 | Plugin command IDs are `<plugin>-<verb>` everywhere they are stored or shown. No dotted IDs. | **Owner ruling, 2026-09-27.** Spec 015 is amended in parallel so that namespaces resolve through an owner registry, and 016 registers `plugin:<name>` in it (DEP-2, DEP-3). |
| D-016-20 | Plugin runs get a sibling named refusal, `plugin-command-local-only`: the constant `PLUGIN_COMMAND_LOCAL_ONLY = "plugin-command-local-only"` together with the table entry `LOCAL_ONLY["plugin"]`, mirroring the app pair (`APP_COMMAND_LOCAL_ONLY` and `LOCAL_ONLY["app"]`), both in `command_registry.py`. `main` has both the app constant and the table, and every refusal site reads the table, so the plugin kind is one entry there plus its constant, with no call-site change. They do not reuse `app-command-local-only`. It applies at the same edges 015 uses (run sync, telemetry export, hosted dispatch, `execution/contract._admit`). A private or customer plugin's record gets the leak-rule refusal instead, which is checked first. | The reason is the same (frozen `^dk-` wire contracts, DK-OS handoff deferred), so it stays one mechanism. Reusing the app constant would count plugin runs as app runs in `withheld: N (…)` and show a message that names apps. |
| D-016-21 | *Orchestrator ruling 2026-09-28, pending owner confirmation.* T003's live-index fixtures (`tests/fixtures/marketplaces/live-private.yaml`, `live-public.yaml`) are hand-written to mirror the live indexes' shape, not copies: the auto-mode classifier refused copying private-repo content into this repo. FR-001's "the live indexes validate unchanged" is therefore checked by `dkify marketplace validate` in each marketplace repo's own CI, not by a copy here. | A copy of a private repo's file in a public tool's tree is the leak 016 exists to prevent; the shape is what dkify's schema must accept, and each marketplace's CI validates its real file. |
| D-016-22 | *Orchestrator ruling 2026-09-28, pending owner confirmation.* T008's `test_frozen_contracts_unchanged` runs `.dk/scripts/check-frozen-schemas.py` by path rather than holding a second set of sha256 pins. | One set of pins, which the `[FROZN]` tag already runs; two would drift. |
| D-016-19 | DK-OS v3 supersedes Carbon as the target for plugin registration. Realigning registration visibility and refusing private or customer entries are a DK-OS handoff, deferred until after 016. Plugin run records stay withheld from sync with the named refusal (D035), and the frozen contracts are unchanged. | **Owner ruling, 2026-09-27.** |

## DK-OS handoff (deferred until after 016)

DK-OS v3 supersedes Carbon as the control plane for plugin registration (owner ruling,
2026-09-27; D-016-19). Nothing here is built in 3.2.

- Realign `dk.plugin.registration.v1`'s `visibility` (`shared|private|community`, D015)
  to A003's source-based model (`public|private` plus an optional `customer:` scope,
  carried by the source) as a new schema version, agreed with DK-OS's registry.
- DK-OS's registry must refuse a private or customer-scoped entry from any other source
  (A003 consequence).
- Until then, dkify sends no marketplace plugin registrations. Plugin run records stay
  withheld from sync with the named refusals (FR-027 for private sources, D035 for public
  plugin commands), and the frozen contracts `dk.execution.v2`, `dk.run.sync.v2` and
  `dk.routing.v1` are unchanged. The existing run-sync path receives nothing new from 3.2
  plugins except core-command records that touched a public plugin's files.

## Clarifications

*`/dk-clarify` records this feature's sessions here. Link source features as references;
never copy their Q&A as this feature's answers.*

### Session 2026-09-27 — 016-marketplace-plugins — 2026-09-28T02-44-32Z-dk-clarify-c857d06809e5

Run under `dkify_mode: auto`. Every answer below is an **autonomous assumption**, not a
user answer, and is open to owner review like the decision log.

- **Q1: How is the lock's "content hash of the entry's files" computed?** (FR-021, FR-022)
  - Options: (A) the git tree object ID of the entry's `path` at the SHA; (B) sha256 over
    the sorted (relative path, NUL, bytes) of the `path` subtree; (C) a per-file hash map
    stored in the lock.
  - **Answer: B.** Source: autonomous assumption.
  - Rationale: A is only a second copy of what the SHA already proves, and it changes
    between SHA-1 and SHA-256 repos. C bloats the lock and duplicates manifest hashes. B is
    independent of git internals and line-ending settings, and it can be recomputed from any
    fetched copy. Tradeoff: file modes and empty directories are not covered, and neither
    affects rendered output.
  - Updated: FR-021.
- **Q2: How does `upgrade --check` know which SHA the manifest was rendered from?** (FR-023,
  FR-024, US2 scenario 3)
  - Options: (A) a per-owner record in `.dk/manifest.json` of the rendered-from SHA and
    content hash; (B) a `rendered_sha` column in the lock; (C) put the SHA in the owner
    string.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: C breaks FR-020. B makes the lock describe two states, the requested one and
    the rendered one, which defeats reviewing the lock as the pin. A keeps the lock as intent
    and the manifest as what is on disk, so a hand-edited lock is detected offline. Tradeoff:
    one new manifest field, which needs a manifest schema bump in the plan.
  - Updated: FR-023.
- **Q3: Where do fetched plugin sources and plugin environments live?** (FR-013, FR-026)
  - Options: (A) a per-user cache outside the project, keyed by name and SHA; (B) vendored
    into `.dk/plugins/<name>/` and committed; (C) inside the project but gitignored.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: B commits private-source code into consuming repos, which widens the gap
    recorded in D-016-09. C duplicates the same SHA across every checkout and worktree. A
    shares one copy per SHA and keeps private code out of project history. Tradeoff: running
    a plugin command on a fresh clone needs source access (verification does not, per
    FR-023). `.dk/plugins/<name>/` still holds only the seeded project-owned config
    (D-016-17).
  - Updated: FR-026.
- **Q4: When is provenance decided for the leak rule, and what happens to a withheld
  record afterwards?** (FR-027, US3)
  - Options: (A) decided at send time from the current manifest and lock, failing closed on
    plugin command IDs with unknown provenance, with the withheld record counted as handled;
    (B) stamp a private flag on each record when it is written; (C) decided at send time,
    with withheld records retried on every sync.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: B needs a new field on persisted records that feed the frozen
    `dk.run.sync.v2`, and it misses records written before the plugin was installed. C
    repeats the same refusal on every sync, and it would leak a record if the plugin were
    later republished from a public source. A needs no contract change. Failing closed on
    `<name>-<verb>` for an uninstalled plugin covers the add-then-remove case. Tradeoff: a
    public plugin's records that are still pending when it is removed are withheld too,
    which is conservative and reported.
  - Updated: FR-027.
- **Q5: How is the customer-name list supplied to `marketplace validate`, and how does it
  match?** (FR-028, D-016-08)
  - Options: (A) `--customer-names <file>`, one per line, case-insensitive whole-word match;
    (B) an environment variable holding a comma-separated list; (C) a fetch from a private
    source.
  - **Answer: A.** Source: autonomous assumption.
  - Rationale: a file can come from a CI secret without the names reaching a committed file
    or the process list. B is awkward for names that contain commas and shows up in env
    dumps. C adds a network and auth dependency to validate. Whole-word matching avoids false
    hits on substrings. The refusal names the entry and file but not the customer name, so a
    public repo's CI log never prints it. Tradeoff: a name written with unusual separators
    (for example `acme-corp` against `Acme Corp`) needs both forms in the list.
  - Updated: FR-028.
