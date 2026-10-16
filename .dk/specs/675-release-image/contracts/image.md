# Contract: the release image `ghcr.io/data-kinetic/dkify`

What a consumer may rely on. A change to anything here is a contract change: it is said in the release notes of the version that makes it.

## Reference

- Pin: `ghcr.io/data-kinetic/dkify@sha256:<64 hex>` (the multi-platform index digest from the release record). Platforms: `linux/amd64`, `linux/arm64`.
- Tags (convenience, never moved): `vX.Y.Z` and the full 40-hex commit. There is no `latest`.
- The package also holds the frozen 3.x runner images, tagged with `release/3.0`/`release/2.x` commits. Those are a different image (the 3.x execution runner) and are not covered by this contract.

## Contents

| Path / property | Value |
|---|---|
| Base | `python:3.14-slim` (Debian trixie) by digest |
| dkify | installed non-editable into the system site-packages; `dkify` on `PATH` (`/usr/local/bin/dkify`) |
| Runtime dependencies | from `uv.lock`, hash-checked (today: PyYAML) |
| Wheel depot | `/dkify/dist/dkify-X.Y.Z-py3-none-any.whl` — exactly one file, the wheel that is installed; its `dkify/_build.json` is `{"sha": "<commit>", "ref": "vX.Y.Z"}` |
| OS tools | `git`, CA certificates (from the Debian snapshot named in the Dockerfile) |
| `dkify --version` | `dkify X.Y.Z (<first 12 of the commit>)` |
| User | `dkify`, uid/gid `10001`, by default; any uid works (`--user "$(id -u):$(id -g)"`) |
| `HOME` | `/home/dkify`, mode `1777` |
| git | `safe.directory = *` in `/etc/gitconfig`, so a mounted repository owned by another uid is accepted |
| `WORKDIR` | `/workspace` (mount the repository here) |
| `ENTRYPOINT` / `CMD` | `["dkify"]` / `["--help"]` |
| Bytecode | precompiled, checked-hash (valid whatever the file times) |

Not in the image: agent CLIs (Claude Code, Codex, OMP), `uv`, `gh`, Node or bun, any project toolchain. `dkify check`'s tag and gate legs run the project's own commands, so a project whose gates need its toolchain installs the wheel from the depot into its own environment instead of running `check` inside this image.

## Labels (image config) and annotations (index)

| Key | Value |
|---|---|
| `org.opencontainers.image.source` | `https://github.com/data-kinetic/dkify` |
| `org.opencontainers.image.revision` | the full commit |
| `org.opencontainers.image.version` | `X.Y.Z` |
| `org.opencontainers.image.created` | the commit's time, `YYYY-MM-DDTHH:MM:SSZ` |
| `org.opencontainers.image.title` | `dkify` |
| `org.opencontainers.image.description` | `dkify: spec-driven development harness — the agent does the work, dkify reports and verifies.` (also an index annotation, for the registry page) |
| `org.opencontainers.image.licenses` | `MIT` |
| `org.opencontainers.image.url` / `.documentation` | `https://github.com/data-kinetic/dkify` / `https://github.com/data-kinetic/dkify/blob/main/image/README.md` |

## Attestations (stored in GitHub and pushed to the registry as referrers)

- SLSA build provenance on the index digest: builder = this repository's `release-image.yml`, source ref = `refs/tags/vX.Y.Z`, source commit = the tag's commit.
- SPDX SBOM on each platform digest.

## Guarantees

- **Reproducible**: building the tag with `scripts/release_image.py reproduce vX.Y.Z` gives the same index digest.
- **Immutable**: a release's tags never move, and the release workflow refuses to overwrite one.
