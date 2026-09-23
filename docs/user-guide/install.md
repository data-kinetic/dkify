# Installing dkify [NOLOG]

The package includes command templates and schemas. Installed harnesses do not
need a source checkout or Carbon authentication for standalone execution.

## Development channel (default)

While dkify is in development, `install.sh` builds from a branch. With no
`DKIFY_MANIFEST` set, it:

1. clones `data-kinetic/dkify` at `DKIFY_REF` (default `main`): a branch, a tag, or a
   full 40-character commit sha. It borrows `gh`'s token when `gh auth status` passes,
   and otherwise uses plain `git` with your credential helper.
2. stamps the clone with `scripts/stamp-build.py --sha <commit>`.
3. runs `uv tool install --force --python 3.12` on it.

```bash
gh api -H 'Accept: application/vnd.github.raw' repos/data-kinetic/dkify/contents/install.sh | bash
DKIFY_REF=my-branch bash install.sh            # a branch, from a checkout
DKIFY_REF=$(git rev-parse HEAD) bash install.sh   # an exact commit (full sha only)
DKIFY_SOURCE=~/Code/dkify bash install.sh      # a local clone's committed HEAD
```

The stamp is the reason to use the script instead of a bare `uv tool install`.
`_build.json` is generated and gitignored, so a source install without it reports
`provenance: unknown`. There is one installed binary per machine, and every session on
the machine shares it. The installer always works from a fresh clone, so it never
writes into or refuses your working tree, and what it installs is always a commit.

After installing, it checks which `dkify` your `PATH` resolves to. If uv's tool bin is
not on `PATH`, or an older `dkify` (a pip or venv install) comes ahead of it, the
installer says so on stderr instead of printing `Run: dkify --version`.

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
stable updates. When no pilot is available, use the development channel above. Never relabel a branch build as a pilot.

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
`dkify upgrade`). Scheduling is opt-in. On the certified path, neither installation nor update falls back
to a moving branch; the development channel above is the explicit exception.

## Development

Source development is not a certified distribution. Prefer `DKIFY_SOURCE=/path/to/dkify
bash install.sh`, which stamps the build. A bare `uv tool install --from /path/to/dkify dkify`
works, but it installs unstamped.

Inside the dkify repository, use its `.dk/.venv` for development and test commands.
Voice integration is deferred from2.2; no microphone setup is required.
