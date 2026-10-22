# The dkify release image

`ghcr.io/data-kinetic/dkify` is dkify, installed and ready to run, for CI jobs and clusters. This page is for the people who use the image and the people who release it. What the image holds and promises is in `.dk/specs/675-release-image/contracts/image.md`.

- Platforms: `linux/amd64` and `linux/arm64`.
- Tags: `vX.Y.Z` and the full 40-character commit. Tags never move. There is no `latest`.
- The package is private. Reading it needs a token with access (see [Who can pull it](#who-can-pull-it)).
- The same package also holds older images of the 3.x runner, tagged with commits of `release/3.0`. They are a different image and are not covered here.

## Pin a release

After an image release succeeds, its `release-image` run summary names the digest and the `release-image-record` artifact contains `release-out/image.json` and `release-out/notes.md` beside the root-level SBOM files. Choose the successful run for `vX.Y.Z`, replace `RUN_ID` below with its numeric id, and download the artifact within 90 days:

```bash
gh run list -R data-kinetic/dkify --workflow release-image.yml
gh run download RUN_ID -R data-kinetic/dkify --name release-image-record --dir release-record
python3 -m json.tool release-record/release-out/image.json
REF=$(python3 -c 'import json; print(json.load(open("release-record/release-out/image.json"))["reference"])')
```

Confirm the record's tag and commit, then retain it with your pin. It names the index digest, each platform digest, the proof that two builds agreed and the attestation URLs. The artifact expires after 90 days; the run summary carries the same digest and notes. GitHub Releases and wheel release assets remain frozen.

## Run it

```bash
docker run --rm "$REF" --version                       # dkify X.Y.Z (<first 12 of the commit>)
docker run --rm -v "$PWD:/workspace" --user "$(id -u):$(id -g)" "$REF" check
```

- The image runs as `dkify` (uid 10001), and any other uid works: pass `--user` so files written into a mounted repository belong to you. `HOME` is `/home/dkify`, writable by everyone, and git accepts a mounted repository owned by another uid.
- `WORKDIR` is `/workspace`. `ENTRYPOINT` is `dkify`, so what follows the image is a dkify command.
- The image has git and CA certificates. It has no agent CLI, no `uv`, no Node and none of a project's toolchain. `dkify check` runs a project's own gate commands, so a project whose gates need its toolchain installs the wheel (next section) into its own environment instead.

## Install its wheel

The image holds exactly one file in `/dkify/dist/`, the wheel that is installed in it:

```bash
id=$(docker create "$REF") && docker cp "$id":/dkify/dist/. ./dist && docker rm "$id"
pip install ./dist/dkify-X.Y.Z-py3-none-any.whl
```

## Who can pull it

The package is private. Nothing here needs a secret that is not already in the repository's settings.

### dk-alchemy-v3 CI

1. In the package settings (`https://github.com/orgs/data-kinetic/packages/container/dkify/settings`), under "Manage Actions access", add `data-kinetic/dk-alchemy-v3` with the role **Read**. A repository the package is not linked to needs this grant; the link to `data-kinetic/dkify` gives that repository access by itself.
2. In the workflow, grant the job `permissions: packages: read` and log in with the job's token:

```yaml
permissions:
  contents: read
  packages: read
steps:
  - env:
      TOKEN: ${{ secrets.GITHUB_TOKEN }}
      ACTOR: ${{ github.actor }}
    run: printf '%s' "$TOKEN" | docker login ghcr.io -u "$ACTOR" --password-stdin
  # Shape 1: run the image on the checked-out repository
  - run: docker run --rm -v "$PWD:/workspace" --user "$(id -u):$(id -g)" ghcr.io/data-kinetic/dkify@sha256:<digest> check
  # Shape 2: take the wheel out of the image and install it next to the project's own toolchain
  - run: |
      id=$(docker create ghcr.io/data-kinetic/dkify@sha256:<digest>)
      docker cp "$id":/dkify/dist/. ./dkify-dist && docker rm "$id"
      pip install ./dkify-dist/*.whl
```

Shape 2 is the one to use when `dkify check` has to run the project's tests, linters or build: the gates need those tools, and the image does not carry them.

A GitHub `container:` job that runs actions inside the image needs `options: --user root`, because actions write to the runner's workspace as root.

### DK-OS cluster

The cluster pulls with the pull secret `ghcr-secret` (reflected into the namespaces; `k8s/base/api/deployment.yaml` in DK-OS). GitHub Packages accepts a personal access token (classic) and nothing else for a registry login. So `ghcr-secret` must belong to an identity that can read the `dkify` package, with a classic token that has only the scope `read:packages`. Check it before relying on it, with a throwaway pod that pulls the digest:

```bash
kubectl run dkify-pull-check --rm -it --restart=Never --image=ghcr.io/data-kinetic/dkify@sha256:<digest> \
  --overrides='{"spec":{"imagePullSecrets":[{"name":"ghcr-secret"}]}}' -- --version
```

DK-OS's probe B3 accepts only a 40-hex commit or a `sha256:` digest as a pin; both are what a release gives.

## Verify where an image came from

The release workflow attests build provenance on the index digest and an SBOM on each platform digest, in GitHub and as referrers in the registry. You need the GitHub CLI and a login that can read the repository.

```bash
# provenance: built by this repository's release-image workflow, from this tag
gh attestation verify "oci://$REF" -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z

# the SBOM of one platform (use that platform's digest from image.json)
gh attestation verify "oci://ghcr.io/data-kinetic/dkify@sha256:<platform digest>" -R data-kinetic/dkify \
  --predicate-type https://spdx.dev/Document/v2.3
```

A digest this repository did not build fails the check. Attestations need GitHub Enterprise Cloud for an internal repository; if the release fails at the attest step with a plan error, the release stops before the record is written, and the owner is told.

## Reproduce a release

Anyone with Docker and read access can rebuild a tag and compare:

```bash
git fetch --tags
python3 scripts/release_image.py reproduce --tag vX.Y.Z --cpuset 0-1
```

It builds the tag's own commit once, with no cache and in a fresh builder, for both platforms, and compares the index digest with the registry's `vX.Y.Z` (or with `--expect sha256:...`). Exit 0 means the same digest; 1 means a different one, with both printed; 2 means a tag or digest it could not resolve. `--cpuset` keeps the builder polite on a shared machine; leave it out in CI. The builder is removed by its exact name when the command ends.

## For the release owner

**What a release is.** A version bump merged to `main` is tagged `vX.Y.Z` by `tag-version`. When that run created the tag, it dispatches `release-image` on the tag. The workflow refuses anything that is not a `vX.Y.Z` tag on a commit of `main` whose version equals the tag. Then it:

1. builds both platforms twice with no cache and stops if the two digests differ;
2. builds and smoke-tests both platforms, before anything is pushed;
3. pushes by digest, checks the pushed digest equals the reproduced one, then adds the tags `vX.Y.Z` and the commit, and refuses to move a tag that already exists;
4. smoke-tests what was pushed;
5. attests provenance and one SBOM per platform;
6. writes `image.json` and `notes.md` into the 90-day `release-image-record` artifact and appends the same digest/notes to the run summary. Consumers retain the downloaded record with their pin.

**Cutting a release.**

```bash
uv run scripts/bump_version.py patch --dry-run     # look
uv run scripts/bump_version.py patch --pr          # open the bump PR
```

Merge the PR. `tag-version` tags, `release-image` runs (about 30 minutes with emulated arm64). Watch it with `gh run list --workflow release-image`.

**Retrying.** A failed run is safe to start again; nothing moves. Re-dispatch on the tag:

```bash
gh workflow run release-image.yml --ref vX.Y.Z
```

A tag whose digest already matches is left alone; a tag at another digest fails the run and nothing is pushed. A person's `git push` of a `v*` tag starts the same workflow.

**Once, after the first release.** Grant dk-alchemy-v3 read on the package and confirm DK-OS's `ghcr-secret` can pull (above).

**Optional.** Make `image / build` a required check on `main`. It runs on every pull request with `contents: read` and pushes nothing: two cacheless amd64 builds must agree, and both platforms must build and pass the smoke test. It has no path filter, so it always reports.

## Move a pin

Every input is pinned and changes only in a commit that moves it. After any of these, run `python3 scripts/release_image.py verify-reproducible --platform linux/arm64 --cpuset 0-1` and then `build --load` and `smoke` as in `.dk/specs/675-release-image/quickstart.md`; the pull request check repeats them for both platforms.

| Input | Where | How to move it |
|---|---|---|
| Dockerfile frontend | first line of `image/Dockerfile` | new `docker/dockerfile:X.Y.Z@sha256:<digest>` |
| Base image | `ARG PYTHON_IMAGE` | new `python:3.14-slim@sha256:<digest>` |
| uv | `ARG UV_IMAGE` | the same version as `.github/uv-version.toml`; a test holds the two equal |
| OS packages | `ARG DEBIAN_SNAPSHOT` | a snapshot after the base image's build date, format `YYYYMMDDTHHMMSSZ` |
| Build backend | `image/build-constraints.txt` | re-run the `uv pip compile` command in its header with the new hatchling version |
| Runtime dependencies | `uv.lock` | `uv lock`; the image installs them with hashes |
| BuildKit, QEMU | `image/builder.toml` | new image with `@sha256:<digest>` |
| Actions | the three workflows | new 40-hex commit and its `# vX.Y.Z` comment; pick a release at least 14 days old |

A tag is built with the pins it was tagged with: the script reads `image/builder.toml` and the Dockerfile from the tag's own tree.

The fixed snapshot's update query ignores `Valid-Until` freshness, as [Debian documents for historical archives](https://snapshot.debian.org/). Release signatures and package hashes remain checked. This option applies to that query only; it is not a persistent APT setting or a reason to advance a snapshot pin merely because time passed.

## If something fails

- **`release-image` red before the push**: nothing was published. Read the failed step; fix on `main`; re-tag only through a new version.
- **Reproducibility check red**: something in the build depends on time, order or the host. Compare the two digests it prints; the usual causes are an unpinned input or a file whose timestamp is copied into a layer.
- **Snapshot archive unreachable** (`snapshot.debian.org` rate limit or outage): re-run the job. There is no fallback mirror on purpose, because a live mirror would break reproducibility.
- **Push denied**: the package's "Manage Actions access" was edited and no longer lists `data-kinetic/dkify` with Write.

## Licenses and component notices

The image's `org.opencontainers.image.licenses` label is `Apache-2.0 AND MIT-0` for dkify's implementation and explicitly listed scaffold assets. It does not relicense Python, Debian, Git, PyYAML or other independently installed components. Their upstream licenses and installed notices remain applicable.

dkify's license texts, NOTICE, scope guide, third-party notes and REUSE.toml are available in `/usr/share/doc/dkify/` and in the installed Python distribution's license files. Match the image's source/revision labels and retained SBOM to the exact source commit when reviewing component notices and any corresponding-source obligations. Public distribution still needs the [rights and publication review](../docs/licensing-review.md); a successful image build or license label is not that clearance.
