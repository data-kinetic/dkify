# T026: live PR and cross-host proof (2026-10-21)

The owner selected artifact-only delivery; no GitHub Release or image publication
was performed. T027's first real release, registry attestations and redispatch
proof remain held. This evidence proves the PR checks and local reproduction.

## Corrective PR818

Source head `6d4fc4e67ae9926a878ea5de5259cfbcb1900b00`; GitHub's synthetic
merge commit `020c9840c204977278fcf39164bad31e493cfcdb`, ref
`refs/pull/818/merge`, version 3.10.1, SOURCE_DATE_EPOCH 1792561997.

- [Complete CI run39552114794](https://github.com/data-kinetic/dkify/actions/runs/39552114794): success.
- [Image run39552114871, job119063424954](https://github.com/data-kinetic/dkify/actions/runs/39552114871/job/119063424954): success.
- Both independent cacheless linux/amd64 CI builds produced
  `sha256:3899e2e909f9a04111563b1e816943aa157f27878bd7542d54f0f15698424e0a`.
- All six smoke checks passed separately on each of linux/amd64 and linux/arm64:
  exact version/commit, help, uid10001, init and sync as the default user,
  init and sync as another uid, and the depot wheel/build metadata.

CI pins: BuildKit
`moby/buildkit:v0.33.1@sha256:cec9f139f45e93c5c69c60f8b07cfad9f43f4ef6b6a6cd917527fea5ff2e3dea`;
binfmt
`tonistiigi/binfmt:qemu-v10.2.3@sha256:400a4873b838d1b89194d982c45e5fb3cda4593fbfd7e08a02e76b03b21166f0`.

## Local reproduction of that exact merge commit

Docker Desktop server29.8.2, buildx0.37.2, desktop-linux context. No host
installation or configuration change. Commands from the corrective worktree:

```sh
git fetch origin pull/818/merge
git rev-parse FETCH_HEAD
DKIFY_IMAGE_BUILDER_PREFIX=dkify-818-repro uv run python scripts/release_image.py verify-reproducible \
  --commit 020c9840c204977278fcf39164bad31e493cfcdb \
  --ref refs/pull/818/merge --platform linux/amd64 --cpuset 0-1
```

Exit0; `equal: true`; both local cacheless digests equal the CI digest above.
Non-release DKIFY_REF normalizes to the exact commit SHA. The command used two
fresh builders sequentially, cpus0-1, OCI output only, without pushing or loading
the resulting image. Its finally-cleanup removed every `dkify-818-repro-*`
builder. `docker buildx ls` afterward exactly matched the before inventory
(default and desktop-linux); no other builder was removed or pruned.

## Disposable negative control PR819 (closed unmerged)

Only the Dockerfile runtime change was an appended `RUN false`; the separate
control plan explicitly prohibited merging this branch.

- Negative source `df0e77bc153d421e7e3a0346c560438e45aa9287`, synthetic merge
  `0283e655a96b4812e6ea822fd1ee4248ee8b9e2f`.
  [Image run39552180674, job119063634090](https://github.com/data-kinetic/dkify/actions/runs/39552180674/job/119063634090)
  failed specifically at `[stage-3 4/4] RUN false`, exit1.
- Restored source `aa36d90f4270785fb5d65fdfcc8393c67adc8819`, synthetic merge
  `cefebf4f82b5fc8b594e423a8f4ced5a7c62da0c`.
  [Image run39552429654, job119064414921](https://github.com/data-kinetic/dkify/actions/runs/39552429654/job/119064414921)
  succeeded. `git diff --name-only 6d4fc4e HEAD` listed only the control plan:
  the Dockerfile and every runtime input were restored exactly.
- Both restored CI cacheless amd64 builds produced
  `sha256:81f332b0aefd21ae050eec167afff9283fc5ef708034b204412c69f7983ec1ec`;
  all twelve smoke checks passed (six per platform). Its digest differs from
  PR818 because the stamped synthetic commit differs; no cross-commit equality
  is claimed.
- PR819 closed unmerged after retaining both runs. Its companion pytest run
  39552429651 was cancelled after the image proof completed; it is not used as
  merge evidence. PR818 still requires complete CI at its final head.

## Registry unchanged

Read all package versions, including untagged buildx children, before the live
controls and after both controls/local reproduction:

```sh
gh api --paginate 'orgs/data-kinetic/packages/container/dkify/versions?per_page=100' --jq '.[].name'
```

Both sets contain251 unique digests; added=[], removed=[]. SHA256 of the sorted
digest names joined with newline and a final newline is
`ccfdc7d2d8fa32e77b1f7ba527f9a3da5a69bc0f0592af084ee63ee7f09ec4f5`
for each snapshot. These PR workflows use contents:read, no registry login and
no push. Publication remains temporarily paused until the artifact-only fix is
merged and corrected main passes; re-enabling is not a release dispatch.

## Review repair

PR818 thread `PRRT_kwDOUIeTPs6upA_t` correctly identified that an atomic
documentation rewrite dropped scripts/bump_version.py's executable mode.
Restored100755 with no content change; direct `./scripts/bump_version.py --help`
exits0 and prints usage. No version bump or release operation was invoked.
Future atomic rewrites must preserve existing mode bits.
