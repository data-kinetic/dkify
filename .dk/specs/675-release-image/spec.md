# Feature specification: a reproducible, attested dkify release image on GHCR, proven on every pull request

**Feature**: `675-release-image`   **Branch**: `675-release-image`   **Created**: 2026-10-16
**Input**: Plane DKOSPLAT-43 "dkify S1 Hooks that actually block (exit 2) + release image", milestone "W0 gate: pinned dkify image pulled by DK-OS and Alchemy" — the release-image half, relayed by the operator on 2026-10-16. Nick's code check (2026-10-08) found the hooks half on main (`src/dkify/hooks.py` BLOCK = 2 since `9d0c12fa`) and "No release image: dkify main has no image-build workflow (only ci, runner-heartbeat, tag-version)". Re-checked on `origin/main` `f6212585` (v3.8.1) on 2026-10-16: still true. The only image workflow (`build-runner.yaml`, the 3.x runner image) lives on `release/3.0` and `release/2.x` and is not an ancestor of main. Build: on every release tag, a container image of dkify published to `ghcr.io/data-kinetic/dkify`, multi-arch if the runners allow, reproducible from the tag, labelled with its source commit, with an SBOM and a provenance attestation if GitHub's own actions do it without new secrets, and the digest written where consumers read it (release notes and a machine-readable file) so they can pin `image@sha256:…`. A pull-request job builds the image without pushing, so a broken Dockerfile is red on the PR (the dk-os DKOSPLAT-82 lesson). A smoke test runs `dkify --version` and one real command inside the built image. The repository is private: document, as operator steps, how DK-OS (on its cluster) and dk-alchemy-v3 (in CI) pull it. Actions pinned by SHA. Under D-31, dk-alchemy v2 is frozen: DK-OS and dk-alchemy-v3 are the consumers. Cutting the first release that publishes an image is the release owner's (Nick's) operator step, not a task.

## User scenarios

### US1 — A consumer pins a released dkify image by digest (P1)

DK-OS (on its cluster) and dk-alchemy-v3 (in CI) want to run, or install from, one exact dkify release without cloning the repository, and to pin it by an immutable reference: their gates refuse moving references (DK-OS probe B3 accepts only a 40-hex commit or a `sha256:` digest). Today nothing is published from main, and the only `ghcr.io/data-kinetic/dkify` images are 3.x runner builds from `release/3.0`.

**Why this priority**: the W0 gate is "pinned dkify image pulled by DK-OS and Alchemy". Nothing else in this feature matters until a release produces an image a consumer can pin.

**Independent test**: after a release run for a tag, the machine-readable record names a digest; `docker run --rm ghcr.io/data-kinetic/dkify@<digest> --version` prints that version and the tag's commit on an amd64 host and on an arm64 host; the wheel copied out of the image installs and reports the same.

**Acceptance scenarios**:

1. **Given** the version-bump PR for `X.Y.Z` merges and `vX.Y.Z` is tagged, **When** the release runs, **Then** `ghcr.io/data-kinetic/dkify:vX.Y.Z` and `ghcr.io/data-kinetic/dkify:<40-hex commit>` both resolve to one multi-platform digest covering `linux/amd64` and `linux/arm64`, with no person starting anything.
2. **Given** a published release, **When** a consumer reads the tag's release notes or its machine-readable record, **Then** both name the same digest and the per-platform digests, and the record parses against its published schema.
3. **Given** the digest, **When** the consumer runs `dkify --version` in the image, **Then** it prints `dkify X.Y.Z (<first 12 of the commit>)`; **When** it copies the wheel out of the image's wheel depot and installs it on a runner, **Then** that install reports the same version and commit.
4. **Given** the image runs as a CI runner's user (an arbitrary uid, e.g. 1001) on a mounted repository, **When** `dkify init` runs there, **Then** it succeeds: no write to a home directory or repository is refused because of who owns it.
5. **Given** a release tag already has an image, **When** the release runs again for that tag (re-run or manual dispatch), **Then** `vX.Y.Z` still points at the same digest afterwards; a run that would produce a different digest publishes nothing and fails, saying so.

### US2 — A broken image build is red on the pull request (P1)

A reviewer needs to see that a change broke the image before it merges, not at the next release (in dk-os, DKOSPLAT-82, broken images stayed hidden because only `main` built them).

**Why this priority**: a release is the wrong place to find out the Dockerfile is broken; the release owner would cut a tag that cannot publish.

**Independent test**: a PR that plants a failing build step gets a red image check; a PR that changes nothing image-related gets a green one; no PR run logs in to or pushes to the registry.

**Acceptance scenarios**:

1. **Given** any pull request (no path or branch filter), **When** CI runs, **Then** an image job builds the image for both platforms and runs the smoke test on each, and fails when either the build or a smoke step fails.
2. **Given** the PR job, **Then** it holds no write permission, references no registry credential and pushes nothing; the registry gains no version from any PR run.
3. **Given** a push to `main`, **Then** the same job runs, so a merge that breaks the build is red on `main` too.

### US3 — A consumer verifies where an image came from (P2)

Security and platform reviewers want to prove that a digest was built by this repository's release workflow from a given tag and commit, and to know what is inside it, without trusting the registry tag.

**Why this priority**: pinning a digest proves the bits do not change; it does not prove who built them or from what. It builds on US1.

**Independent test**: `gh attestation verify` succeeds for the release digest against this repository and the tag ref, and fails for an unrelated digest; the SBOM for each platform is retrievable as an attestation; the image's labels name the source repository, the commit and the version.

**Acceptance scenarios**:

1. **Given** a published release, **When** a reviewer runs `gh attestation verify oci://ghcr.io/data-kinetic/dkify@<digest> -R data-kinetic/dkify --source-ref refs/tags/vX.Y.Z`, **Then** verification passes and names the release workflow and the tag's commit.
2. **Given** a platform digest from the record, **When** the reviewer verifies its SBOM attestation, **Then** it passes and the SBOM lists the image's OS and Python packages.
3. **Given** the image, **When** its config is inspected, **Then** the OCI labels carry the source URL, the full commit, the version and a creation time equal to the commit's time.
4. **Given** the release workflow, **Then** it uses no repository or organisation secret: only its own job token and OIDC identity.

### US4 — Anyone rebuilds a release from its tag and gets the same digest (P2)

The release owner, or a consumer auditing a release, wants to rebuild the image from the tag and obtain the identical digest, so "built from this tag" is checkable rather than asserted.

**Why this priority**: it turns the provenance claim into something anyone with the source can check; a spike on 2026-10-16 showed it is achievable (two no-cache builds of `f6212585` gave the same digest). It builds on US1.

**Independent test**: two independent, cacheless builds of the same tag yield the same multi-platform digest, and it equals the published one; a documented local procedure reproduces it on a developer machine.

**Acceptance scenarios**:

1. **Given** a release run, **When** it builds the tag twice without any cache before publishing, **Then** the two digests are equal, and the published digest equals them; unequal digests publish nothing and fail the run, naming the two digests.
2. **Given** a developer with Docker and the tag checked out, **When** they follow the documented procedure, **Then** they obtain the published digest.
3. **Given** a change that would make the build non-reproducible (for example a timestamp written into the image), **When** the release runs, **Then** it fails before publishing.

### US5 — Operators know how DK-OS and dk-alchemy-v3 pull the private image (P3)

The image is private. The people wiring DK-OS's cluster and dk-alchemy-v3's CI need exact, minimal steps: which credential, which scope, which package setting, and how to pin and verify.

**Why this priority**: the image is useless to a consumer that cannot pull it, but these are configuration steps outside this repository; they follow once US1 publishes.

**Independent test**: following the documented steps, a person with org access can pull the digest with a read-only credential, and a workflow in another repository can pull it with its own job token once access is granted.

**Acceptance scenarios**:

1. **Given** the operator documentation, **When** an operator follows the DK-OS steps, **Then** they know the credential type and scope the cluster's pull secret needs and how to confirm a pod can pull the digest.
2. **Given** the documentation, **When** a dk-alchemy-v3 maintainer follows the CI steps, **Then** they know which package setting grants their repository read access, which job permission to set, and the two consumption shapes (run the image, or install its wheel).
3. **Given** the documentation, **When** the release owner cuts a release, **Then** they know the steps: bump, merge, what runs, how to retry, and where the digest appears.

### Edge cases

- **The tag is pushed by the workflow token.** `tag-version.yml` pushes `vX.Y.Z` with `GITHUB_TOKEN`, and GitHub starts no workflow for an event caused by that token (except a dispatch). The release must still start without a person.
- **A tag pushed by a person** (outside `tag-version.yml`) also gets its image, once.
- **The tag does not match the version in `pyproject.toml` at that commit**, or the tagged commit is not on `main`: nothing is published, and the run says which.
- **A manual run on a branch**, not a tag: refused; nothing is built or published.
- **A tag older than this feature** (v3.8.1 and before have no image definition): refused with that reason; no image is invented for it.
- **The image for the tag already exists**: identical digest → success with nothing pushed; different digest → failure, nothing pushed (scenario US1-5).
- **Two runs for the same tag at once** (a re-run while one is in flight): they never interleave.
- **The registry or attestation service fails mid-run**: the run is red; re-running the same tag completes it without changing the digest (the published record is written last, from what is actually in the registry).
- **The dated OS package archive is unreachable**: the build fails; it never falls back to a live mirror, which would silently change the bits.
- **The arm64 build or its smoke fails while amd64 passes**: nothing is published.
- **A pull request from a fork**: the PR job needs no secret and holds no write grant, so it runs the same way.
- **The 3.x runner images** already in `ghcr.io/data-kinetic/dkify` (251 versions, each tagged with a `release/3.0` or `release/2.x` commit): untouched; a release image never takes or moves one of their tags.
- **The image run with no command**: prints dkify's help, not an error.
- **A smoke step whose output is piped**: a failing command still fails the step (no exit status lost to a pipe).

## Requirements

### Functional requirements

- **FR-001**: Each release tag `vX.Y.Z` on `main` MUST publish a container image of dkify built only from that tag's tracked files to `ghcr.io/data-kinetic/dkify`. *(US1)*
- **FR-002**: The image MUST be published for `linux/amd64` and `linux/arm64` behind one multi-platform digest. *(US1)*
- **FR-003**: A release image MUST carry exactly two registry tags, `vX.Y.Z` and the full 40-hex commit, and never `latest` or any other tag that moves; an existing release tag MUST never be re-pointed to a different digest, and no tag of the existing 3.x runner images is touched. *(US1)*
- **FR-004**: The release MUST start without a person when `tag-version.yml` creates the tag, MUST also run for a release tag pushed by a person, and MUST be re-runnable for an existing tag by the release owner; a run for a non-tag ref, a tag that differs from the commit's `pyproject.toml` version, a commit not on `main`, or a tree without the image definition MUST publish nothing and fail naming the reason. Concurrent runs for one tag MUST NOT interleave. *(US1)*
- **FR-005**: The release MUST write the multi-platform digest and each platform's digest to human-readable release notes for the tag and to a machine-readable record that follows a published, versioned schema, both readable with read access to the repository; the run summary MUST show the same. *(US1)*
- **FR-006**: The image MUST contain dkify installed non-editable with its runtime dependencies pinned by lockfile hashes, `git` and CA certificates, and the exact wheel it installed in a fixed wheel-depot path; `dkify --version` in the image MUST report the version and the tag's commit, as an `install.sh` install does. *(US1)*
- **FR-007**: The image MUST run as a non-root user by default and MUST work under any uid: its home directory is writable by any uid, and git accepts a mounted repository owned by another uid. With no command, it MUST print dkify's help. *(US1)*
- **FR-008**: Every pull request, and every push to `main`, MUST build the image for both platforms and smoke-test each, with no path or branch filter, no registry login, no write permission and no push; a failed build or smoke step MUST fail the job. *(US2)*
- **FR-009**: The smoke test MUST check, per platform: `dkify --version` prints exactly the expected version and commit; in a fresh git repository inside the container, `dkify init` and then `dkify sync --check` succeed as the default user and as an arbitrary uid; the wheel depot holds exactly one wheel, whose version and stamped commit match. Any failing check fails the smoke (no status lost to a pipe). The release MUST run it before publishing and again against the published digest. *(US1, US2)*
- **FR-010**: The image MUST carry OCI labels for source repository, revision (the full commit), version, creation time (the commit's time, not the build's), title, description, licence and documentation URL, and the multi-platform index MUST carry the same description so the registry shows it. *(US3)*
- **FR-011**: The release MUST publish a signed build-provenance attestation for the multi-platform digest that binds it to this repository, the release workflow, the tag ref and the commit, and a signed SBOM attestation for each platform digest, both verifiable with the GitHub CLI, using no secret beyond the workflow's own token and OIDC identity. *(US3)*
- **FR-012**: Every input to the build MUST be pinned in the tag's tree: base image and helper images by digest, the dated OS package snapshot, uv and the Python build backend by exact version and hash, runtime dependencies by lockfile hash, the image builder by digest, and the Dockerfile frontend by digest; all timestamps MUST come from the commit. Before publishing, the release MUST build the tag twice without cache and refuse to publish unless both multi-platform digests are equal; the published digest MUST equal them. *(US4)*
- **FR-013**: The repository MUST document a local procedure that rebuilds a release from its tag and compares the result with the published digest, and the procedure MUST use the same build entry point as CI. *(US4)*
- **FR-014**: Every action used by the workflows this feature creates or changes MUST be pinned by full commit SHA, with the version in a comment; a test MUST fail on an unpinned `uses:` in those workflows. *(US2, US3)*
- **FR-015**: The repository MUST document, as operator steps: how DK-OS's cluster pulls the image (credential type, scope, pull secret, check); how dk-alchemy-v3's CI pulls it (package access grant, job permission, run-the-image and install-the-wheel shapes); how to verify provenance and SBOM; the release owner's steps (cut, retry, where the digest appears); and how to move each pinned input. *(US5)*
- **FR-016**: The project's statements about releases (AGENTS.md "Versions and releases", the `tag-version.yml` and `scripts/bump_version.py` comments, README and UPGRADING) MUST describe what a release now produces. *(US1, US5)*
- **FR-017**: The capability ledger MUST carry a `release-image` row listing the tests that prove this feature. *(US1, US2, US3, US4)*

### Key entities

- **Release image**: the multi-platform image built from one release tag; identified by its digest; carries two registry tags (`vX.Y.Z`, the commit) and OCI labels; holds the installed dkify and its wheel depot.
- **Platform image**: one platform's manifest under the release image (`linux/amd64`, `linux/arm64`); has its own digest and its own SBOM.
- **Release record**: the machine-readable statement of one release image — version, tag, commit, image name, multi-platform digest, platform digests, creation time, the run that produced it, attestation references and the reproducibility result; versioned schema.
- **Release notes**: the human-readable counterpart of the record for the tag: how to pull, pin, verify and install.
- **Attestation**: a signed statement about a digest — build provenance (multi-platform digest) or SBOM (platform digest).
- **Pinned input**: anything the build consumes from outside the tag's tree (base image, OS package snapshot, tools, build backend, builder, frontend), named in the tree by an immutable identifier.

## Success criteria

- **SC-001**: For a release tag, a consumer goes from the machine-readable record to a running `dkify --version` that prints the tag's version and commit, on amd64 and on arm64, using only the digest; the image is available within 30 minutes of the tag being created, with no person involved.
- **SC-002**: A pull request that plants a failing build step gets a red image check, and the same PR without it gets a green one; across all PR runs, the registry gains zero versions.
- **SC-003**: Two independent cacheless builds of the release tag produce the same multi-platform digest, equal to the published one; a local rebuild following the documentation reproduces it.
- **SC-004**: Provenance verification of the published digest against this repository and the tag ref passes, and fails for a digest this repository did not build; SBOM verification passes for each platform digest.
- **SC-005**: Re-running the release for an existing tag leaves what `vX.Y.Z` resolves to unchanged, in 100% of runs.
- **SC-006**: The feature adds zero repository or organisation secrets and zero lines to `src/dkify` (the core line budget is unchanged).
- **SC-007**: Each planted violation fails a test: an action pinned by tag, a push or write grant in the PR job, a moving registry tag, a base image without a digest, an OS package source without a snapshot date, a uv version that differs from `.github/uv-version.toml`.

## Assumptions

- **Consumers** are DK-OS and dk-alchemy-v3 (D-31: dk-alchemy v2 is frozen). DK-OS's pods already pull private GHCR images through a reflected `ghcr-secret` (`k8s/base/api/deployment.yaml`); dk-alchemy's existing principle-tags workflow copies the wheel from `/dkify/dist/` of the 3.x image, a shape DK-OS's B3 probe uses as its control.
- **One package.** The release image goes to the existing `ghcr.io/data-kinetic/dkify` package (private, linked to this repository), alongside the 3.x runner images, which stay as they are. Their tags are `release/3.0` or `release/2.x` commits, so they cannot collide with a `main` commit or a `v*` tag.
- **The image is the dkify CLI, plus its wheel.** It is not the DK-OS hosted runtime (`dkos-runtime`, plan-lazarus §6), and not the 3.x execution runner (no execution worker, no command digest file).
- **The wheel inside the image is part of the image**, not a published wheel: the 2026-10-05 owner decision (PR #565: "no wheels until the backlog is clear") is about wheels as release artifacts, and nothing is attached as a wheel anywhere.
- **Which release is first** is the release owner's operator step (Nick): v3.8.1 and earlier have no image definition in their trees and get no image.
- **Runners**: image jobs run on GitHub-hosted Ubuntu runners. The trinity pool has no Docker socket (`.github/runners/README.md`), and the org has about two concurrent hosted jobs, so each workflow uses one hosted job per run where it can.
- **Making the PR image check required** is a repository setting (main has no branch protection today), so it is an operator step, not a task.
- **No vulnerability-scan gate.** The 3.x image failed its build on a CRITICAL Trivy finding; the brief asks for an SBOM, not a gate, and a scan gate would fail releases on base-image advisories nobody in this repository can fix that day. The SBOM attestations let consumers scan.
- **The SHA-pin check** covers the workflows this feature creates or changes; the floating tags in `ci.yml` (`actions/checkout@v4`, `astral-sh/setup-uv@v6`, `oven-sh/setup-bun@v2`) are outside the brief and are reported, not changed.

## Clarifications

### Session 2026-10-16

- Q: Where do the release notes and the machine-readable record live, given AGENTS.md's "no wheels and no GitHub releases until the backlog is clear" (owner, 2026-10-05)? → A: a GitHub Release for the tag whose body is the notes and whose only asset is the record (`image.json`); never a wheel. AGENTS.md, the `tag-version.yml` comment and `bump_version.py`'s docstring are updated to say image releases carry notes and the record. **Operator sign-off required before merge** (the release owner confirms an image release may create a GitHub Release). If refused, the release step is dropped and the record lives in the run summary, the run artifact and the attestation; the rest of the feature is unchanged. (source: assumption) — the brief (DKOSPLAT-43, Nick, after the freeze) asks for release notes; PR #565's owner-decision text freezes wheels, and a notes-only release attaches none. Alternatives: an orphan `release-images` branch (an odd write path, no notes), or run artifacts only (expire after 90 days, so not where consumers read).
- Q: Which registry tags does a release image carry? → A: exactly `vX.Y.Z` and the full 40-hex commit; no `latest`, `X.Y` or `X`. (source: assumption) — the 3.x image's rule (DA-15, "never a moving tag"), and DK-OS's B3 probe treats a moving tag as no pin at all; the commit tag lets a consumer that pins commits (`.github/dkify.pin` style) find the image.
- Q: How does the release start, when `tag-version.yml`'s `GITHUB_TOKEN` push of the tag triggers no workflow? → A: `tag-version.yml` dispatches the release workflow on the new tag's ref after pushing it (a dispatch is the one event that token may cause); the release workflow also runs on a pushed `v*` tag and on manual dispatch for retries. (source: assumption) — running on the tag ref makes the provenance name `refs/tags/vX.Y.Z`, which is what a consumer verifies. Alternatives: build inside `tag-version.yml` (provenance would name `main`), `workflow_run` (runs on the default branch, not the tag), a PAT (a new secret).
- Q: What does "reproducible from the tag" have to mean? → A: bit-for-bit: two independent cacheless builds of the tag give the same multi-platform digest, enforced before publishing, and a documented local rebuild gives it too. (source: assumption) — the 2026-10-16 spike achieved it (`sha256:f6ced4f2…` twice for `f6212585`, linux/arm64), so the strict reading costs only release-time build minutes. The weaker reading ("inputs pinned") would leave the claim unchecked.
- Q: Which platforms, built how? → A: `linux/amd64` and `linux/arm64`, in one job on a GitHub-hosted amd64 runner, emulating arm64; pull requests build both. (source: assumption) — the content is pure Python plus `git`, so emulation costs minutes, not correctness, and one job keeps within the org's ~2 concurrent hosted jobs. Native arm64 runners (`ubuntu-24.04-arm`, available to private repositories since 2026-01-29) would need a second job and an index-merge step; kept as a later optimisation.
