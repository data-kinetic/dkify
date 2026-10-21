# Quickstart: 675-release-image

How to check the feature by hand. Shared machine: one Docker build at a time, `--cpuset 0-1`, and nothing removed by pattern.

## 1. Build and smoke one platform locally (≈2 min on 2 CPUs)

```bash
python3 scripts/release_image.py context                         # version, commit, epoch, pins
python3 scripts/release_image.py build --platform linux/arm64 --load dkify:local-arm64 --cpuset 0-1
python3 scripts/release_image.py smoke --image dkify:local-arm64 --platform linux/arm64 \
  --version "$(python3 -c 'import tomllib;print(tomllib.load(open("pyproject.toml","rb"))["project"]["version"])')" \
  --commit "$(git rev-parse HEAD)"
docker rmi dkify:local-arm64
```

The build uses `git archive HEAD`: commit first, or the build will not see your change.

## 2. Prove reproducibility locally

```bash
python3 scripts/release_image.py verify-reproducible --platform linux/arm64 --cpuset 0-1
# {"digest": "sha256:…", "digests": ["sha256:…", "sha256:…"], "equal": true}
```

Plant a violation to see it fail: add `RUN date > /etc/built-at` to `image/Dockerfile`, commit on a scratch branch, re-run: exit 1 naming two digests. Drop the commit.

## 3. Reproduce a published release

```bash
git worktree add ../dkify-vX.Y.Z vX.Y.Z && cd ../dkify-vX.Y.Z
python3 scripts/release_image.py reproduce --tag vX.Y.Z --cpuset 0-1       # needs read access to the package
```

## 4. Verify a published release (consumer view)

```bash
gh run download RUN_ID -R data-kinetic/dkify --name release-image-record --dir release-record
python3 -m json.tool release-record/release-out/image.json
D=$(python3 -c 'import json;print(json.load(open("release-record/release-out/image.json"))["reference"])')
echo "$GH_PAT_READ_PACKAGES" | docker login ghcr.io -u <you> --password-stdin   # classic PAT, read:packages
docker run --rm "$D" --version                        # dkify X.Y.Z (<commit[:12]>)
gh attestation verify "oci://$D" -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z
```

## 5. What CI shows

- Every PR: check `image / build` — reproducibility (amd64), build + smoke amd64, build + smoke arm64. Nothing logs in to the registry.
- A release: `tag-version` → "dispatched release-image for vX.Y.Z" → `release-image` run → 90-day `release-image-record` artifact with `release-out/image.json` and `release-out/notes.md` beside root-level SBOM files; the run summary shows the digest and notes. Replace `RUN_ID` with the successful run for the chosen tag and retain the downloaded record with the pin.
