# Research: 849-project-dkify-pins

## R1. Where does a run switch to the pinned build?

- **Decision:** in Python, at the top of `cli._run`, before the `--version` fast path. Find the project root by
  walking up from the cwd; resolve its pin (FR-002); when it names a kept build other than this one, `os.execv`
  that build's Python with the same argv. Set `DKIFY_PIN_EXEC=1` so a build never re-dispatches. Commands that
  manage builds or the machine stay on the machine build: `versions`, `setup`, `upgrade`, `doctor`.
- **Rationale:**
  - Measured on this machine: `~/.dk/bin/dkify --version` takes 10–20 ms through the shim (5 runs). One extra exec
    in a pinned repo is about 30–40 ms, inside the 60 ms `--version` and 80 ms hook budgets.
  - Python can read `.dk/config.toml` with `tomllib`, and the JSON and pin files with the same code doctor uses.
  - An unpinned repo pays one directory walk and one small file read, which the timing tests already bound.
- **Alternatives considered:**
  - **Dispatch in the POSIX shim.** TOML and JSON parsing in `sh` is fragile, and a git worktree under `.dk/runs/`
    does not carry the gitignored files a cache would need.
  - **A per-project shim.** Hooks render one command line for every agent, so a per-project path would need a
    render change in every repo.

## R2. How is a kept build installed?

- **Decision:** `dkify versions add <sha|tag>` reuses `upgrade.resolve_target` and `upgrade.stage_target` (a trusted
  upstream, an immutable commit, a private checkout). It then builds and installs the way
  `upgrade_bootstrap.prepare_candidate` does: a stamped `_build.json`, `uv build --wheel`, and `uv tool install`
  in `isolated_environment`, with `UV_TOOL_DIR` set to `<DKIFY_HOME>/versions/<sha>/tools`. A receipt
  (`versions/<sha>/receipt.json`) records the commit, version and interpreter path. Once installed, the build needs
  no network.
- **Rationale:** it adds no new trust path (spec Clarifications), and the code path is proven for upgrade
  candidates.
- **Alternatives considered:**
  - **`uv tool install` into the user's tool dir.** That would replace the machine install.
  - **`pip install git+…@sha`.** No content digest, and it inherits the user's index configuration.

## R3. How does an install over an existing one show its impact (US3)?

- **Decision:** `install.sh` stays the bootstrap. When a working dkify is already installed and the source is the
  trusted upstream (no `DKIFY_SOURCE`), it runs the installed build's `dkify upgrade --plan <tmp> --ref <ref> --all`.
  That plan already carries:
  - per-project `settings.review.v1` rows with `inherited-change` classifications;
  - `shared_impact.affected_roots`.

  It then prints the impact summary, adding the pin status per root. With no inherited change, it continues as
  today. Otherwise it stops unless consent is given (`DKIFY_YES=1`, the recommended answer to the pending
  clarification), and then runs `dkify upgrade --apply <plan> --yes`.

  For `DKIFY_SOURCE` (a local checkout, which the reviewed upgrade does not trust), it prints the same summary from
  a new read-only `dkify setup --sync-all --plan`, run by the candidate checkout, and keeps today's install. That
  path is developer-only and says so.

  The same fallback serves an installed build without `dkify upgrade`, detected by `dkify upgrade --help` exiting
  non-zero. 3.10.0 is such a build: `git cat-file -e 3dc362b7:src/dkify/upgrade.py` fails. The candidate's own `config.review` then supplies the inherited changes.
  It compares each project's effective values under the installed build (`dkify --json config`, run by that
  build) with the candidate's defaults.
- **Rationale:** the reviewed upgrade already finds default changes and records consent, journal and rollback (the
  spec's "reuse" assumption). A source that path does not trust gets visibility, not a weaker trust rule.
- **Alternatives considered:**
  - **A hand-kept `behaviour-changes.toml` register (the intent's W4).** It duplicates `inherited-change` for
    settings and drifts by hand.
  - **Teaching `dkify upgrade` to trust local paths.** That is a security policy change, out of scope.
- **Open (pending clarification):** whether consent is required when changes exist. The plan builds the
  `DKIFY_YES` gate, defaulting to required, and lists the decision as a risk.

## R4. "How to keep the old behaviour" for an inherited change

- **Decision:** derived, not written by hand. For an `inherited-change` row whose key is in `config.defaults.toml`,
  print `set <key> = <old value> in .dk/config.local.toml` (the gitignored local layer, `config.layer_files`).
  `config.review`'s redaction rules still apply to the value.
- **Rationale:** every such change is a packaged default, and the local layer overrides it without a commit. This
  is the exact advice given to dk-os on 2026-10-25.
