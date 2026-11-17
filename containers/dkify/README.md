# dkify container

The optional dkify container builds from one committed repository tree. Run the helper from the repository root; it archives tracked files, uses the target commit’s pinned inputs and supplies reproducible build metadata.

```bash
python3 scripts/release_image.py context
python3 scripts/release_image.py build --platform linux/arm64 --load dkify:local
python3 scripts/release_image.py smoke --image dkify:local --platform linux/arm64 --version VERSION --commit COMMIT
python3 scripts/release_image.py verify-reproducible --platform linux/amd64,linux/arm64
```

Use the version and full commit reported by `context` for the smoke arguments. Builds require Docker with buildx and support for the requested platforms. The helper removes builders it creates for itself; a named builder belongs to its caller. No command above pushes an image.

## Inputs and historical builds

The current definition consists of `Dockerfile`, `Dockerfile.dockerignore`, `build-constraints.txt`, `builder.toml` and this guide in `containers/dkify/`. The build context remains the archived repository root. The adjacent Dockerfile ignore file allows only wheel build inputs; local changes and untracked files are excluded by the Git archive.

Older supported commits keep the same five inputs under `image/`. The helper selects the layout from the target commit, including its builder pins, and rejects incomplete or ambiguous definitions. It never rewrites an old Dockerfile or substitutes current pins.

```bash
python3 scripts/release_image.py reproduce --tag vX.Y.Z --expect sha256:DIGEST
```

Reproduction builds both supported platforms without cache and compares the result with the expected digest. Without `--expect`, it resolves the tag in the registry. Commits predating the container definition cannot be reproduced as images.

## Pin maintenance

Update the digest-pinned Python base, uv image and Dockerfile frontend in `Dockerfile`; keep uv aligned with `.github/uv-version.toml`. OS packages use a dated Debian snapshot. Build requirements in `build-constraints.txt` require exact versions and hashes. BuildKit and binfmt digests live in `builder.toml`. After any input change, verify two cacheless builds and smoke both linux/amd64 and linux/arm64. Platform support must already exist; local verification does not authorize host reconfiguration.

## Release ownership

The release workflow validates tag/version/main ancestry, verifies reproducibility and smoke behavior before publishing, refuses to move existing tags, and records the digest, provenance and SBOM links in the run summary and 90-day `release-image-record` artifact. Retry a failed authorized release on the same tag only after checking its retained evidence; an already matching digest is a no-op. Never replace a conflicting tag.

Tagging produces the release tag and the image digest. A GitHub Release is cut from that tag — `v3.22.0` (2026-11-16)
was the first, after the owner lifted the 2026-10-05/2026-10-21 freeze — with the package's changelog section as its
notes and the image digest named in them; it is the owner's action on the tag, so a tag may exist without a Release
page. Standalone wheel publication is still not enabled — the `package-release` workflow is disabled — so a release
carries no wheel assets. Publishing the image and its release does not authorize a registry visibility change or any
other release action beyond the tag it names.
See [the project guide](../../README.md), [upgrade guidance](../../UPGRADING.md) and
[licensing](../../LICENSING.md).

## Consume a published image

Use a verified digest rather than a floating tag:

```bash
docker run --rm ghcr.io/data-kinetic/dkify@sha256:DIGEST --version
docker run --rm -v "$PWD:/workspace" --user "$(id -u):$(id -g)" ghcr.io/data-kinetic/dkify@sha256:DIGEST check
```

The image runs as an unprivileged user and holds one wheel under `/dkify/dist/`. Verify the release’s provenance and platform SBOMs before use. Retained historical source remains subject to its original review boundaries; relocation does not establish publication clearance.
