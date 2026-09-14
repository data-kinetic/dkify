# Installing dkify [NOLOG]

The package includes command templates and schemas. Installed harnesses do not
need a source checkout or Carbon authentication for standalone execution.

## Pilot installation

Download the named pilot, verify its checksums, then install its wheel explicitly:

```bash
gh release download v2.2.0rc1 --repo data-kinetic/dkify
sha256sum --check SHA256SUMS
uv tool install ./dkify-2.2.0rc1-py3-none-any.whl
dkify --version
```

Pilot availability depends on the release verification workflow completing. A
pilot is not an accepted stable fleet baseline and is never selected by automatic
stable updates. Do not substitute a moving branch when a release is unavailable.

## Accepted stable installation

Download the installer from the reviewed release revision and set `DKIFY_MANIFEST`
to the certified shared Carbon/dkify manifest:

```bash
DKIFY_MANIFEST=/path/to/accepted.json bash install.sh
```

The manifest pins the wheel checksum, package version, source commit, compatible
contracts, images and acceptance evidence. The installer verifies the wheel in a
temporary environment before the packaged validator/updater activates a managed
installation. Existing installations remain intact on failure. Python3.11+ with
venv support is required. Private GitHub release artifacts use authenticated `gh`;
credentials are not inserted in command-line URLs.

Use `dkify fleet upgrade --manifest /path/to/accepted.json` for subsequent stable
updates and `dkify fleet rollback` to restore the previous installation. Repository
scaffold changes remain separate proposals (`dkify upgrades scan` then explicit
`dkify upgrade`). Scheduling is opt-in. Neither installation nor update falls back
to GitHub main.

## Development

Source development is deliberately explicit and is not a certified distribution:

```bash
uv tool install --from /path/to/dkify dkify
```

Inside the dkify repository, use its `.dk/.venv` for development and test commands.
Voice integration is deferred from2.2; no microphone setup is required.
