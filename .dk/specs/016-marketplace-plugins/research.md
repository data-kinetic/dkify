# Research — 016-marketplace-plugins

Phase 0 of [plan.md](plan.md). Each topic is an unknown from the Technical Context, settled
with a decision, its rationale and the alternatives weighed. Code references are to the
tree at `ddc1d5d`.

---

## R1 — How dkify reads a marketplace: git subprocess, not the GitHub API

- **Decision**: every source read is a `git` subprocess against a URL built from the source
  string. `owner/repo` becomes `https://github.com/<owner>/<repo>.git`; anything else
  (`https://…`, `ssh://…`, `git@…`, an absolute or `./`-relative local path) is passed to git
  unchanged. Three operations only:
  1. `git ls-remote --tags <url> refs/tags/<name>--v*` to list published tags and their
     commits (resolve, `update`, `validate`'s immutability check).
  2. `git init` + `git fetch --depth 1 <url> <sha>` (falling back to fetching the tag ref)
     into a temporary directory inside the per-user cache, to materialise one commit.
  3. `git show <sha>:marketplace.yaml` from that fetch to read the index at the resolved
     commit.
- **Rationale**: one code path serves GitHub, any other git host and the local fixture repos
  the tests need (D-016-03). Git already honours the user's credential helpers, so dkify never
  touches a token for `ssh` or helper-configured hosts. The GitHub REST API would need a
  token in dkify's process for private repos and would not serve local paths at all.
- **Alternatives considered**: GitHub REST/GraphQL (`/repos/{o}/{r}/git/refs/tags`, tarball
  download): needs dkify to hold the token and a second path for non-GitHub sources.
  `gh repo clone`: requires `gh` for every source, including public and local ones.
  Full `git clone`: fetches the whole history of the marketplace for one entry.

## R2 — Credentials: the user's own, passed through, never held

- **Decision** (revised at Stage 2 review, 2026-09-28): for a `github.com` URL with `gh` on
  `PATH`, dkify **appends** `-c credential.https://github.com.helper=!gh auth git-credential`
  for that one invocation, after the user's own helpers and with no reset, so a fetch behaves
  exactly like the user's own `git clone`. If that call fails with an access error, it is
  retried **once** with the reset form, `-c credential.https://github.com.helper=` followed by
  the `gh` helper, so `gh` alone answers (this covers a stale keychain token that answers
  first and is refused). `gh` reads `GH_TOKEN`/`GITHUB_TOKEN` itself, or its own stored
  login. When `gh` is absent, git's own configured helpers apply unchanged and there is no
  retry. dkify never reads, copies, logs or writes a
  token value; it never places one in `argv` or in a file. Every git invocation runs with
  `GIT_TERMINAL_PROMPT=0` so a missing credential fails fast instead of prompting.
- **Failure mapping**: a non-zero `git` exit whose stderr matches an auth/visibility pattern
  (`Authentication failed`, `could not read Username`, `Repository not found`, `403`, `401`,
  `Permission denied (publickey)`) becomes `SourceAccessError(source)` whose message is
  exactly `needs read access to <source>; run \`gh auth login\``. A local path that does not
  exist becomes `SourceAccessError` with the remedy "check `marketplace.sources`". Git's
  stderr is **never** echoed raw (a helper can print a URL with embedded credentials); it is
  classified and discarded.
- **Rationale**: FR-011 and the non-goal "storing, caching or brokering any GitHub token".
  `gh auth git-credential` is the documented way to lend `gh`'s login to git without copying
  it, and it is the helper `gh auth setup-git` installs.
- **Alternatives considered**: `http.extraHeader` with a basic-auth header built from
  `GH_TOKEN` — puts the token in `argv`, visible in the process list, which breaks `[NOLOG]`.
  `GIT_ASKPASS` script that echoes `GH_TOKEN` — writes an executable dkify has to clean up and
  duplicates what `gh` already does.

## R3 — Where fetched sources and plugin environments live

- **Decision**: `<cache>/dkify/plugins/<name>/<sha>/src/` holds the entry's `path` subtree at
  that SHA; `<cache>/dkify/plugins/<name>/<sha>/venv/` holds its runtime environment.
  `<cache>` is `$DKIFY_CACHE_DIR` if set, else `$XDG_CACHE_HOME` if set, else `~/.cache`, on
  every platform. Materialisation writes to `<sha>.tmp-<pid>/` and renames into place, so a
  killed fetch never leaves a half-populated SHA directory that a later run would trust. A
  cached `src/` is re-hashed (R5) before use and discarded on mismatch.
- **Rationale**: Clarification Q3. One copy per SHA serves every checkout and worktree, and
  private source never enters project history. `DKIFY_CACHE_DIR` is what tests point at a
  `tmp_path`. `~/.cache` on macOS too keeps one rule and matches `uv`'s own default.
- **Alternatives considered**: `platformdirs` — a new runtime dependency for one path, against
  principle 5. `~/Library/Caches` on macOS — a second rule for no user-visible gain.
  `~/.dk/` — that directory holds credentials (`~/.dk/credentials.json`); caches and secrets
  should not share a directory whose mode matters.

## R4 — Plugin runtime environment

- **Decision**: a plugin's optional `runtime:` block names a `pyproject.toml` project inside
  the entry and its console-script entry point. dkify builds the environment with
  `uv venv <cache>/…/<sha>/venv` + `uv pip install --python <that venv> <cache>/…/<sha>/src/<runtime.path>`
  and invokes the plugin by absolute path to the venv's script. `uv` is resolved the same way
  the installer and build stamp already resolve it (`runtime_setup.py`). The environment is
  keyed by SHA, so a pin change is a different directory, which is what "rebuilt whenever the
  pin changes" (FR-026) means mechanically. A rendered command body invokes the plugin
  through `dkify plugin exec <name> -- <args>`, which resolves the SHA from the lock, builds
  the environment on first use and `exec`s the script. The rendered file therefore never
  holds a cache path (which is per-user and would make the render machine-specific and break
  `upgrade --check`).
- **Rationale**: FR-026, A003's NFR-002 amendment. `plugin exec` keeps renders
  byte-identical across machines, and it is the single place that fails with FR-012's
  message on a fresh clone without source access.
- **Alternatives considered**: `uv tool install` — installs into a user-global tool directory
  keyed by package name, not SHA, so two projects pinning two versions collide. Writing the
  cache path into rendered files — machine-specific bytes in committed files.
  Importing the plugin into dkify — forbidden by FR-026.

## R5 — Content hash

- **Decision**: Clarification Q1, made unambiguous (see the refinement below): `sha256:` +
  hex over the files of the entry `path` subtree at the SHA, sorted by POSIX relative path,
  each contributing `relpath || 0x00 || u64be(len) || raw bytes`. Computed from `git ls-tree -r --name-only <sha> -- <path>`
  and `git cat-file blob` in the fetch directory, never from a working-tree checkout (so
  `core.autocrlf` cannot change it). One function, `content_hash(files: Iterable[tuple[str, bytes]])`,
  is used by `add`, `update`, the cache re-check, `validate`'s "changed without a version bump"
  check and the tests.
- **Alternatives considered**: see Clarification Q1 (git tree ID; per-file map).
- **Refinement (D034)**: the literal Q1 layout is ambiguous. Files `a` = `X` and `b` = `Y`
  serialise to `a\0Xb\0Y`, and so does the single file `a` = `Xb\0Y`. Two different trees
  would share one hash, which defeats the "tag moved" check. Each record therefore also
  carries the 8-byte big-endian length of its bytes, after the NUL:
  `relpath || 0x00 || len(bytes) as u64be || bytes`. This is still Q1's option B (sorted
  path, NUL, raw bytes, git-independent) with the one field that makes it unambiguous.
  `data-model.md` states the exact byte layout, and FR-021's wording is updated to match.

## R6 — Version ranges and semver

- **Decision**: `requires.dkify` is a PEP 440 specifier set (`>=3.2,<4`) checked with
  `packaging.specifiers.SpecifierSet` against `dkify.__version__`, through 015's
  `app_harness.validate.requires_error` (DEP-5). **Corrected at T001:** that function uses
  packaging's *default* pre-release handling, not `prereleases=True`, so `3.2.0rc1` fails
  `>=3.2` and passes `>=3.2.0rc1`. 016 does not change it. Whether an rc should satisfy the
  final range is an open question for 015's T026 guide. Entry and plugin `version` fields
  are strict semver `MAJOR.MINOR.PATCH` with optional `-prerelease` (regex, no dependency).
  `packaging` is already a runtime dependency (`pyproject.toml:24`).
- **Rationale**: packs already write `dkify: '>=1.0'`, a PEP 440 shape; keeping one syntax
  means an evolved `pack.yaml` needs no rewrite of its range. DEP-5 lands the enforcement; 016
  calls it.
- **Alternatives considered**: npm-style caret ranges — a second syntax and a parser to write.

## R7 — Fixture marketplaces in tests

- **Decision**: `tests/fixtures/marketplaces/public/` and `tests/fixtures/marketplaces/private/`
  are plain committed trees (a `marketplace.yaml`, `plugins/<name>/…`), plus a
  `history.yaml` in each that lists the releases to replay (`commit: <message>`, the files
  changed, `tag: <name>--v<version>`). A session-scoped conftest fixture,
  `marketplace_factory`, builds each into a real git repo under `tmp_path_factory` by
  replaying that history, so tags point at distinct commits. Each test gets a fresh copy via
  `git clone --mirror` when it will retag or push. Sources in test projects are the absolute
  path of that repo (D-016-03). The defect fixtures for SC-007 are one extra history step
  each (move a tag; edit content without a bump; add `scope` to the public index; add a
  customer name; add a private dependency; add an entry-level `visibility`).
- **Rationale**: a nested `.git` directory cannot be committed inside dkify's repo, so a
  literal committed git repo is impossible; a replayed history is deterministic, reviewable
  as plain files and still exercises real `git ls-remote`/`fetch`. FR-034 and SC-005 are about
  real git behaviour, not a mock.
- **Alternatives considered**: committing a `git bundle` binary — unreviewable in a diff.
  Mocking the git layer — would not prove the auth-less fetch path (US7).

## R8 — Proving "no network" (SC-002)

- **Decision**: the test replaces `subprocess.run`/`subprocess.Popen` inside
  `dkify.marketplace.source` with a function that fails the test, and patches
  `socket.socket.connect` to raise, then runs `dkify upgrade --check`. It also removes
  `DKIFY_CACHE_DIR`'s contents first, so a pass cannot be explained by a warm cache.
- **Rationale**: the only way `upgrade --check` could reach a source is through
  `marketplace.source`, which is the single module that spawns git (a test asserts no other
  module in `dkify.marketplace` imports `subprocess`).

## R9 — Outbound-path inventory (FR-027, SC-003)

See [contracts/leak-rule.md](contracts/leak-rule.md), which carries the full table from the
code. Decision on mechanism:

- **Decision**: one predicate module, `dkify.marketplace.leak`, exposes
  `classify(record_view) -> Refusal | None` where `record_view` is the command ID plus the
  file paths the record names, and `Provenance.load(project_root)` reads `.dk/manifest.json`
  and `.dk/dkify.lock` once per send. Every outbound path calls it at the point where it has
  selected a batch and before it serialises, and emits a `Refusal` into its own report. The
  send cursor advances past a refused record exactly as it does past a sent one.
- **Rationale**: FR-027 says provenance is decided at send time from the current manifest and
  lock. A single predicate is what makes "every path" testable as a parametrised suite over
  the inventory (FR-029), and it keeps the frozen wire contracts unchanged: nothing is added
  to a record, a record is only not sent.
- **Alternatives considered**: stamping a flag on the record at write time (Clarification Q4,
  option B). A filter at the HTTP client layer — too late: the client sees a serialised batch
  and cannot name the record it withholds without re-parsing a frozen format.

## R10 — Manifest "rendered-from" record (Clarification Q2)

- **Decision**: `.dk/manifest.json` gains a top-level `sources` object keyed by owner string,
  `{"plugin:hubspot": {"sha": "<40 hex>", "content_hash": "sha256:…", "ref": "hubspot--v1.0.0"}}`,
  and `SCHEMA_VERSION` (`scaffold/manifest.py:35`) goes from 1 to 2. `_serialize` writes
  `schema: 2` **only when `sources` is non-empty**, and `schema: 1` otherwise. The reader
  accepts both and treats an absent `sources` as `{}`. `upgrade` and `plugin add/update/remove`
  write it; `--check` reads it.
- **Rationale**: Clarification Q2 option A. A top-level map keyed by owner is "once per owner,
  not per row" and leaves the row shape (and every existing reader of rows) untouched. The
  conditional version is the compatibility decision. A project with no plugins stays
  byte-identical and readable by 3.1. A project with plugins is refused by an older dkify
  (`load` returns `state="future"` for `schema > SCHEMA_VERSION`), and that refusal is the
  right outcome: a dkify that rewrote the file would drop `sources` and would not know what
  the `plugin:` rows were. **Corrected in the Stage 1 review:** `load` returning `future` is
  not enough, because several load-then-save paths never check `state`. The minimum safe
  version is **3.1.0**, which ships the `manifest.save` guard (it refuses a `future` or
  `invalid` manifest in memory or on disk) before any schema-2 writer exists. 3.0.0rc4 and
  older can clobber a schema-2 manifest through `pack add` (`_aggregate_env`), writing
  schema 1 with only `.env.example`. A malformed `sources` row is refused the same way
  (`state="invalid"`), never read as `corrupt`, which would rebuild the manifest without it.
- **Alternatives considered**: always writing 2, which makes every 3.2 upgrade lock out
  teammates still on 3.1, including projects that never install a plugin. Adding `sources`
  without a bump, which lets 3.1 silently drop the record on its next write.

## R11 — Retiring the connectors pack

- **Decision**: delete `templates/packs/connectors/`; add `connectors` to a
  `RETIRED_PACKS = {"connectors": ("dkify plugin add hubspot", "dkify plugin add google")}`
  table in `dkify.packs`, consulted by `pack add` (named error) and by an `upgrade` step and a
  doctor check that report, never delete, an existing `pack:connectors` owner (D-016-13).
  `tests/test_schemas.py:229` pins "connectors uses the mapping form" for `runtime.tests`; that
  test moves to a synthetic `pack.yaml` so the mapping form stays covered by the `dk.pack.v1`
  schema.
- **Rationale**: FR-033, SC-009. The existing retired-vendored mechanism
  (`packs/retired_vendored.json`) is about runtime files already vendored into projects and
  stays as it is.
