# Research: 675-release-image

Every entry: Decision, Rationale, Alternatives considered. Facts were checked on 2026-10-16 against `origin/main` `f6212585` (v3.8.1), the GitHub API and a bounded local Docker spike.

## R0 — Does main build an image today?

**Decision**: No; the plan builds one from nothing on main.
**Rationale**: `origin/main:.github/workflows/` holds `ci.yml`, `runner-heartbeat.yml`, `tag-version.yml`. The only image workflow, `build-runner.yaml` (PR #51, 2026-09-08; publishes `ghcr.io/data-kinetic/dkify:<40-hex sha>`), and `release.yml` are on `release/3.0` and `release/2.x`; `git merge-base --is-ancestor 0bff841a origin/main` is false. `.github/runners/Dockerfile` is the self-hosted runner image, unrelated.
**Alternatives considered**: port `build-runner.yaml` and `deploy/dkify/Dockerfile` from `release/3.0` — rejected: they build the 3.x execution runner (`dkify.execution.worker`, `scripts/stamp-build.py`, `commands-digest.txt`), none of which exist on main, publish on every `main` commit rather than on release tags, and use floating Python and Alpine packages.

## R1 — Can the image be bit-for-bit reproducible? (spike)

**Decision**: Yes; FR-012 takes the strict reading. The recipe:
1. Build context = `git archive <commit>` extracted to a temp dir (tracked files only, mtimes = commit time), with an allowlist `image/Dockerfile.dockerignore`.
2. `# syntax=docker/dockerfile:1.27.1@sha256:…`, base `python:3.14-slim@sha256:…`, uv from `ghcr.io/astral-sh/uv:0.12.23@sha256:…`, builder `moby/buildkit:v0.33.1@sha256:…` (docker-container driver).
3. OS packages from a dated Debian snapshot: `apt-get --snapshot <YYYYMMDDTHHMMSSZ> update|install` (trixie's apt 3.0 rewrites every source, security included, to snapshot.debian.org); then delete apt lists and caches, `/var/log/{apt,dpkg.log,alternatives.log}`, `/var/cache/ldconfig/aux-cache`, `*-old` files and `/etc/*-` backups. `useradd` in trixie honours `SOURCE_DATE_EPOCH` for the shadow date when the stage declares `ARG SOURCE_DATE_EPOCH` (checked separately, because both spike builds ran on one day: passwd 4.17.4-2 writes day 20739, the commit's, with it set, and 20742, today's, without it).
4. Wheel built with `uv build --wheel --build-constraint image/build-constraints.txt --require-hashes` (hatchling and its dependencies by exact version and hash; hatchling writes reproducible wheels under `SOURCE_DATE_EPOCH`); runtime deps exported with `uv export --frozen --no-dev --no-emit-project` (hashes).
5. Install into the **system** site-packages with the base image's own pip: `pip install --no-deps --require-hashes -r requirements.txt`, then `pip install --no-deps --no-index /dkify/dist/dkify-*.whl`. With `SOURCE_DATE_EPOCH` set, `py_compile` defaults to checked-hash bytecode, which stays valid after timestamps are rewritten.
6. `SOURCE_DATE_EPOCH` = the commit's committer time; `--provenance=false --sbom=false`; exporter `rewrite-timestamp=true`.

**Evidence**: `research/spike.Dockerfile` (the spike, not the product). linux/arm64, two `--no-cache` builds of `f6212585` with the builder's cache pruned between them: `sha256:f6ced4f2d92a598b8370c5d115c48e6de8104b9797003fefc3023a7146c25f8c` both times (59–73 s on 2 CPUs). The first attempt differed in one layer only; two causes found and removed:
- `uv pip install` of a local wheel writes `dkify-*.dist-info/uv_cache.json` with the install timestamp (`{"timestamp":{"secs_since_epoch":…}}`), with and without a hashed requirement → use pip for the install.
- `uv venv`'s `_virtualenv.py` got a timestamp-mode `.pyc` (flags 0) → no venv; system site-packages.
In the reproducible image: `dkify --version` → `dkify 3.8.1 (f621258534b9)`; `dkify/__pycache__/__init__.cpython-314.pyc` flags = 3 (checked-hash); `git version 2.47.3`; one wheel in `/dkify/dist/`. linux/amd64 (emulated on the arm64 host) built in 80 s.
**Alternatives considered**: "inputs pinned" without a digest check (claim unchecked); BuildKit attestations attached to the index (provenance `mode=max` records run ids and times, so the index digest would differ per run); live Debian mirrors with pinned package versions (superseded versions disappear, so old tags stop building); Alpine (same problem; and the 3.x lesson about Perl and git).

## R2 — The image must work for any uid

**Decision**: default `USER 10001:10001` (`dkify`), `HOME=/home/dkify` with mode `1777`, `git config --system safe.directory '*'`, `WORKDIR /workspace`.
**Rationale**: spike, `docker run --user 1001:1001` (a GitHub runner's uid): `dkify init` failed with `/home/dkify/.dk/config.toml: Permission denied` because a `useradd --create-home` home is `0700`. A runner-mounted repository is owned by another uid, and git refuses such a repository without `safe.directory`. GitHub `container:` jobs that run actions in the image need `options: --user root` (documented).
**Alternatives considered**: run as root (scanners and clusters with `runAsNonRoot` refuse it); `DKIFY_HOME=/tmp/.dk` (git's `--global` config would still fail); OpenShift-style group-0 permissions (needs `--group-add 0` on every run).

## R3 — The smoke test's "real command"

**Decision**: in a fresh git repository inside the container: `dkify init . --agents claude` then `dkify sync --check`, as the default user and as uid 1001; plus `--version`, the wheel depot check and the no-command help.
**Rationale**: `init` exercises the packaged share, the renderer, git and the home directory; `sync --check` re-reads what `init` wrote. Both exit 0 on a fresh repo (checked with the dev venv and a throwaway `HOME`/`DKIFY_HOME`), and `sync --check` exits 1 after one render is deleted (`1 file(s) would change`), so it can fail. `dkify check` is not used: it fails by design in a project with no active tags.
**Alternatives considered**: `dkify doctor` (reports missing agent CLIs as errors in a bare container); `dkify --help` (imports almost nothing).

## R4 — How does a release start? (`GITHUB_TOKEN` rule)

**Decision**: `tag-version.yml`, after it pushes a new `vX.Y.Z`, runs `gh workflow run release-image.yml --ref vX.Y.Z` (job permission `actions: write`). `release-image.yml` triggers on `workflow_dispatch` and `push: tags: ['v*']`, and runs on `github.ref` = the tag. Concurrency group per ref, `cancel-in-progress: false`.
**Rationale**: GitHub: events caused by `GITHUB_TOKEN` start no workflow run, except `workflow_dispatch` and `repository_dispatch`. All of v3.7.0–v3.8.1 were tagged by `tag-version.yml` (tagger "Dkify by Data Kinetic", runs 37678665522 … 38481649420), so an `on: push: tags` workflow alone would never have run. A dispatch with `--ref <tag>` runs the workflow file as it is at the tag, so the release is defined by the tag's tree and the provenance's source ref is `refs/tags/vX.Y.Z`. The workflow must exist on the default branch to be dispatchable: true once this feature merges.
**Alternatives considered**: build inside `tag-version.yml` via `workflow_call` (provenance names `refs/heads/main`); `workflow_run` (runs on the default branch); a PAT or App token for the tag push (a new secret; brief forbids).

## R5 — Platforms and runners

**Decision**: `linux/amd64` + `linux/arm64`, one job on `ubuntu-latest`, arm64 emulated through `docker/setup-qemu-action` with the binfmt image pinned by digest.
**Rationale**: the trinity pool has no Docker socket (`.github/runners/README.md`: "Jobs that need Docker … keep `runs-on: ubuntu-latest`"), and the org gets ~2 concurrent hosted jobs. Native `ubuntu-24.04-arm` exists for private repositories since 2026-01-29 (GitHub changelog; 2 vCPU), but a native split needs two jobs plus an index-merge step. Content is Python, git and CA certificates: emulation is slower, not different.
**Alternatives considered**: native arm64 matrix (later optimisation if release time matters); amd64 only (Apple-silicon developers and arm64 nodes would emulate at run time).

## R6 — Attestations and SBOM

**Decision**: `actions/attest@v4.2.2` in provenance mode for the multi-platform digest, and in SBOM mode once per platform digest, each with `push-to-registry: true`; SBOMs from `anchore/sbom-action@v0.24.2` (syft `v1.52.0`, `spdx-json`, `upload-release-assets: false`) run against each platform digest. Job permissions: `id-token: write`, `attestations: write`, `artifact-metadata: write`, `packages: write`, `contents: write`.
**Rationale**: `actions/attest` v4 does provenance, SBOM and custom predicates; `push-to-registry` needs a single OCI subject, so the SBOM, which differs per platform, attests each platform digest, and provenance attests the index a consumer pins. Attestations in private or internal repositories need GitHub Enterprise Cloud; this repository is `INTERNAL`, which exists only under an enterprise. No secret is involved (OIDC + `GITHUB_TOKEN`). GitHub's own container example generates the SBOM with `anchore/sbom-action`. Verify: `gh attestation verify oci://ghcr.io/data-kinetic/dkify@<digest> -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z`; SBOM with `--predicate-type https://spdx.dev/Document/v2.3` on the platform digest.
**Alternatives considered**: BuildKit `--sbom=true --provenance=mode=max` (attached to the index; breaks R1's index reproducibility, and the provenance records run-specific data); one SBOM of the amd64 image attested to the index (GitHub's example; wrong for arm64); `actions/attest-build-provenance`/`attest-sbom` (v4 wrappers around `actions/attest`; one action is fewer pins).

## R7 — Registry tags, idempotence and the existing package

**Decision**: tags `vX.Y.Z` and the 40-hex commit, nothing else. Publish = push the multi-platform image **by digest** (no tag), check the pushed digest equals the reproducibility digest, then add both tags with `docker buildx imagetools create` and re-resolve them. Before pushing: a tag that already resolves to the same digest → nothing pushed (success); to another digest → refuse (exit 1).
**Rationale**: `ghcr.io/data-kinetic/dkify` holds 251 versions of the 3.x runner image, each tagged with a 40-hex commit of `release/3.0`/`release/2.x` (`gh api /orgs/data-kinetic/packages/container/dkify/versions`), so main commits and `v*` tags cannot collide with them. GHCR does not stop a tag from moving; the workflow does. Pushing by digest first means a mismatch never reaches a tag. The packages API lists every manifest as a version (index, each platform manifest, attestation manifests: dk-os lesson 2026-10-05), so any "no rogue push" check counts by digest, not by tag.
The reproducibility check exports with `type=oci` and the push uses `type=image`; with BuildKit v0.33.1 both write an OCI index, and a two-platform probe build gave the same index digest (`sha256:8c1da592f838…`) from `type=oci`, `type=image` and `type=image,oci-mediatypes=true` (2026-10-16). The script still sets `oci-mediatypes=true` explicitly.
**Alternatives considered**: `X.Y`/`X`/`latest` (moving; DK-OS B3 treats them as no pin); a separate package `dkify-release` (the brief names `ghcr.io/data-kinetic/dkify`).

## R8 — Where the digest is written (the release freeze)

**Decision**: a GitHub Release for the tag, body = notes, one asset = `image.json` (schema `dk.release-image.v1`); also the run summary and a 90-day run artifact. Never a wheel. Owner sign-off before merge (spec Clarifications Q1).
**Rationale**: AGENTS.md: "No wheels and no GitHub releases until the PR and issue backlog is clear (owner, 2026-10-05)". PR #565 (Nick, `no-hype-ai`) records the owner decision as "no wheels until the backlog is clear" and describes tag-only bumps. The newer brief from the same owner (DKOSPLAT-43) asks for release notes. A notes-only release attaches no wheel. A GitHub Release is where `gh release view`/`download` and every consumer look, and the release ruleset already makes the tag immutable.
**Alternatives considered**: orphan `release-images` branch with JSON files (an unusual write path, no notes); run artifacts only (expire); the annotated tag message (the tag exists before the digest, and the ruleset forbids updating it); committing the digest to main (needs a PR per release; a `GITHUB_TOKEN` PR gets no CI, PR #565).

## R9 — How consumers pull a private GHCR image

**Decision** (operator steps in `image/README.md`):
- **dk-alchemy-v3 CI**: package settings → "Manage Actions access" → add `data-kinetic/dk-alchemy-v3` with role Read; the job sets `permissions: packages: read` and logs in with `GITHUB_TOKEN`. Two shapes: run the image (`docker run --rm -v "$PWD:/workspace" --user "$(id -u):$(id -g)" ghcr.io/data-kinetic/dkify@sha256:… check`) or copy `/dkify/dist/*.whl` out and `pip install` it (the shape DK-OS's B3 control uses, which needs the project's own toolchain for gates).
- **DK-OS cluster**: the pull secret `ghcr-secret` (reflected into namespaces, `k8s/base/api/deployment.yaml`) must belong to an identity that can read the `dkify` package: a personal access token (classic) with only `read:packages`. Check with a throwaway pod pulling the digest.
**Rationale**: GitHub docs: "GitHub Packages only supports authentication using a personal access token (classic)"; `read:packages` to download; "`GITHUB_TOKEN` can be used if the repository is granted read access to the package"; workflows in the linked repository get access automatically.
**Alternatives considered**: a cross-repo PAT secret in dk-alchemy-v3 (a secret where a grant suffices); making the package public (the repository is internal).

## R10 — Pins (resolved 2026-10-16)

Actions: newest release at least 14 days old at pin time (a cool-down against a compromised fresh release); base image exempt (security fixes matter more than age).

| Input | Pin | Released |
|---|---|---|
| `actions/checkout` | `3d3c42e5aac5ba805825da76410c181273ba90b1` # v7.0.1 | 2026-07-20 |
| `docker/setup-qemu-action` | `99012661954931238ded8c8b007157a8430204e1` # v4.4.0 | 2026-09-15 |
| `actions/attest` | `1e69f48acb82d1966a394da916b4c1698aa569d6` # v4.2.2 | 2026-08-04 |
| `anchore/sbom-action` | `3ad7283483fc7af8ff2b4ea19663c2d5ca935e26` # v0.24.2 (v0.24.3 is 14 days old on 2026-10-16) | 2026-08-28 |
| `actions/upload-artifact` | `043fb46d1a93c77aae656e7c1c64a875d1fc6a0a` # v7.0.1 (v7.0.2 is 9 days old) | 2026-04-10 |
| syft (sbom-action input) | `v1.52.0` | 2026-09-17 |
| Dockerfile frontend | `docker/dockerfile:1.27.1@sha256:4edf897a3ffa55b89f906fc8cc78afdb3f1834cc9c7083565e611a8a7d5fe99e` | 2026-09-30 |
| BuildKit | `moby/buildkit:v0.33.1@sha256:cec9f139f45e93c5c69c60f8b07cfad9f43f4ef6b6a6cd917527fea5ff2e3dea` (v0.34.0 is 9 days old) | 2026-09-30 |
| binfmt (QEMU) | `tonistiigi/binfmt:qemu-v10.2.3@sha256:400a4873b838d1b89194d982c45e5fb3cda4593fbfd7e08a02e76b03b21166f0` | 2026-06-08 |
| base | `python:3.14-slim@sha256:a2b82f3c48559aa0a8446d9af49826b6e2b2016f4cd2afabfe6013ec53729170` (3.14.8, trixie, built 2026-10-06) | — |
| uv | `ghcr.io/astral-sh/uv:0.12.23@sha256:61d393e44e249f2e4b526b6c7ddcecce245946826e608e11c93ad4f5bba55b21` (= `.github/uv-version.toml`) | — |
| Debian snapshot | `20261015T000000Z` (after the base image's build date) | — |
| build backend | `hatchling==1.32.4`, `packaging==26.3`, `pathspec==1.1.1`, `pluggy==1.7.0`, `tomlkit==0.15.2`, `trove-classifiers==2026.9.21.13`, with hashes (`uv pip compile --generate-hashes`; re-generate with the same command when moving it) | — |
| runtime deps | `pyyaml==6.0.3` with hashes, from `uv.lock` | — |

`docker/setup-buildx-action`, `docker/login-action`, `docker/metadata-action` and `docker/build-push-action` are not used: the script creates the builder, logs in with `docker login --password-stdin`, and writes labels from the Dockerfile, so CI and a local rebuild run the same commands. The buildx client on the runner floats with the runner image; the bytes are made by the pinned BuildKit and frontend, and R1's local rebuild uses a different buildx (0.29.1) by design.

## R11 — PR job cost

**Decision**: the PR job builds amd64 twice (two fresh builders, no cache) and compares digests, then builds and smokes amd64 and arm64. Expected 8–12 minutes on one hosted job.
**Rationale**: the release must not be the first place a non-reproducible change shows up; the extra amd64 build is native. The org's ~2 hosted jobs carry only this job per PR (the test and attribution jobs run on trinity).
**Alternatives considered**: reproducibility only at release (a PR that writes a timestamp into the image would block the next release); a path filter (a filtered check never reports; dk-os 012 and dkify's own template reject it).
