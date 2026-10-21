# Tasks: 675-release-image

<!--
Lanes: code and tests `mid`, docs and setup `fast`; fallback one rung up.
Gate on this shared machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>` (the gate is `pytest -n auto`).
Docker: one bounded build at a time (`--cpuset 0-1`); builders and images removed by exact name.
Never push, open a PR or write to Plane. Rows that need a pushed branch or a real release are held (⏸).
Contracts: contracts/release-image-cli.md, contracts/workflows.md, contracts/image.md; data-model.md; research.md.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Check what the gates and the bounded builds need on this machine and record it: the pytest gate passes on the branch at 2 workers, `docker buildx version` is ≥ 0.13, and a `docker-container` builder from the BuildKit image in `research.md` R10 can be created with `cpuset-cpus=0-1` and removed by its exact name — `.dk/specs/675-release-image/research/local-build.md`
- [x] T002 [P] [kind:setup] [model:fast] [fallback:mid] Add the build inputs pinned outside the Dockerfile: the BuildKit and binfmt images by digest, and the hatchling build constraints with hashes (`uv pip compile --generate-hashes --python-version 3.14`, the image's Python; the command in a header comment) — `image/builder.toml`, `image/build-constraints.txt`

## Phase 2 — Foundation

- [x] T003 [kind:code] [model:mid] [fallback:premium] Write the image definition from `research/spike.Dockerfile` with the fixes in `research.md` R1–R2 and the contents and labels of `contracts/image.md`, plus its allowlist dockerignore (FR-006, FR-007, FR-010, FR-012) — `image/Dockerfile`, `image/Dockerfile.dockerignore`
- [x] T004 [kind:test] [model:mid] [fallback:premium] [needs:T003] Test that every input of the image definition is pinned and each rule fails on a planted violation (unpinned base, a live apt source, a uv version that differs from `.github/uv-version.toml`, an unhashed build constraint, a root user, a non-allowlist dockerignore) (FR-012, SC-007) — `tests/unit/test_image_definition.py`
- [x] T005 [kind:code] [model:mid] [fallback:premium] Add `scripts/release_image.py` with `context` (including every `--release` refusal), `build`, `verify-reproducible` and `cleanup` as `contracts/release-image-cli.md` specifies: git-archive context, pins read from the archived tree, builders by exact name (FR-004, FR-012, FR-013) — `scripts/release_image.py`
- [x] T006 [kind:code] [model:mid] [fallback:premium] [needs:T005] Add the `smoke` command: version, help, non-root, init and `sync --check` as the default user and as uid 1001, wheel depot; every check runs, none through a pipe (FR-009) — `scripts/release_image.py`
- [x] T007 [kind:test] [model:mid] [fallback:premium] [needs:T006] Test `context`, `build`, `verify-reproducible`, `smoke` and `cleanup` against temporary git repositories and a stub `docker` on `PATH`, each refusal and each smoke fault proven to fail; `build` passes the index description annotation on multi-platform builds only, and `oci-mediatypes=true,rewrite-timestamp=true` on every `oci` and push output (FR-004, FR-009, FR-010, FR-012) — `tests/unit/test_release_image_script.py`
- [x] T008 [kind:test] [model:mid] [fallback:premium] [intent:verify] [needs:T004,T007] Prove the definition and the script for real, bounded: `verify-reproducible --platform linux/arm64 --cpuset 0-1` reports equal digests, and `build --load` then `smoke` pass for linux/arm64 and linux/amd64; remove every builder and image by exact name; record digests and timings (FR-009, FR-012) — `.dk/specs/675-release-image/research/local-build.md`

## Phase 3 — US2: a broken image build is red on the pull request

- [x] T009 [US2] [kind:code] [model:mid] [fallback:premium] Add the `image` workflow as `contracts/workflows.md` specifies: unfiltered PR and push-to-main triggers, `contents: read` only, reproducibility for amd64, build and smoke for both platforms, exact-name cleanup, every action SHA-pinned (FR-008, FR-014) — `.github/workflows/image.yml`
- [x] T010 [US2] [kind:test] [model:mid] [fallback:premium] [needs:T009] Test the SHA-pin rule and the `image` workflow's invariants (unfiltered triggers, no login, push or write grant, `ubuntu-latest`), each with a planted violation (FR-008, FR-014, SC-007) — `tests/unit/test_image_workflows.py`

## Phase 4 — US1: a consumer pins a released image by digest

- [x] T011 [US1] [kind:code] [model:mid] [fallback:premium] Add `publish` (refuse a tag at another digest, push by digest, tag with a single-source `imagetools create`, re-resolve) and `platforms` (FR-002, FR-003) — `scripts/release_image.py`
- [x] T012 [US1] [kind:code] [model:mid] [fallback:premium] [needs:T011] Add the `dk.release-image.v1` schema and the `record` command that writes the record, the release notes and the job summary (FR-005) — `schemas/dk.release-image.v1.json`, `scripts/release_image.py`
- [x] T013 [US1] [kind:code] [model:mid] [fallback:premium] [needs:T012] Add `github-release`: create the tag's release with the notes and `image.json` only, no-op on the same digest, refuse another digest (FR-005) — `scripts/release_image.py`
- [x] T014 [US1] [kind:test] [model:mid] [fallback:premium] [needs:T013] Test `publish`, `platforms`, `record` (output valid against the schema, with a hand-written validator) and `github-release` with a stub `docker` and `gh`, including a tag that would move and a pushed digest that differs (FR-003, FR-005, SC-005) — `tests/unit/test_release_image_publish.py`
- [x] T015 [US1] [kind:code] [model:mid] [fallback:premium] Add the `release-image` workflow, steps 1–9 and 12–15 of `contracts/workflows.md` (attestation steps come in T018): tag and dispatch triggers, per-ref concurrency, job grants, `context --release`, reproducibility for both platforms, smoke before and after publish, record, artifact, GitHub Release, cleanup (FR-001–FR-005, FR-012) — `.github/workflows/release-image.yml`
- [x] T016 [US1] [kind:code] [model:mid] [fallback:premium] Make `tag-version` start the release: `created` output, `actions: write`, a dispatch on `v<version>` only when it pushed a new tag, checkout SHA-pinned, header comment on what a release now produces (FR-004, FR-016) — `.github/workflows/tag-version.yml`
- [x] T017 [US1] [kind:test] [model:mid] [fallback:premium] [needs:T015,T016] Extend the workflow tests: `release-image` triggers, concurrency, exact job grants, step order (reproduce and smoke before publish), only the tag and the commit passed to `publish`; `tag-version` dispatch guarded by `created == 'true'`; each with a planted violation (FR-003, FR-004, SC-007) — `tests/unit/test_image_workflows.py`

## Phase 5 — US3: a consumer verifies where an image came from

- [x] T018 [US3] [kind:code] [model:mid] [fallback:premium] Add the attestation steps: provenance on the index digest and an SBOM (sbom-action, syft pinned, no release assets) plus its attestation on each platform digest, all pushed to the registry, and pass their URLs to `record` (FR-011) — `.github/workflows/release-image.yml`
- [x] T019 [US3] [kind:test] [model:mid] [fallback:premium] [needs:T018] Test the attestation steps: subjects, `push-to-registry`, the SBOM action's inputs, the exact job grant set, no secret beyond `GITHUB_TOKEN`; each with a planted violation (FR-011, SC-006) — `tests/unit/test_image_workflows.py`

## Phase 6 — US4: anyone rebuilds a release from its tag and gets the same digest

- [x] T020 [US4] [kind:code] [model:mid] [fallback:premium] Add `reproduce`: build the tag's archived tree once without cache in a fresh builder and compare with `--expect` or the registry's `vX.Y.Z` (FR-013) — `scripts/release_image.py`
- [x] T021 [US4] [kind:test] [model:mid] [fallback:premium] [needs:T020] Test `reproduce`: equal exits 0, different exits 1 naming both digests, an unresolvable tag exits 2, the builder is removed by its exact name (FR-013) — `tests/unit/test_release_image_script.py`

## Phase 7 — US5: operators know how DK-OS and dk-alchemy-v3 pull the private image

- [x] T022 [US5] [kind:docs] [model:fast] [fallback:mid] Write the consumer and operator guide: pin from the record, run and mount (`--user`), install the depot wheel, GitHub `container:` jobs, DK-OS (classic PAT `read:packages` behind `ghcr-secret`, a pull check), dk-alchemy-v3 (package Actions access Read, `packages: read`, both shapes), verifying provenance and SBOM, the release owner's steps and retry, the optional required check, reproducing a release, moving each pin (FR-013, FR-015) — `image/README.md`
- [x] T023 [US5] [kind:docs] [model:fast] [fallback:mid] Say what a release now produces (image, notes-only GitHub Release with `image.json`, still no wheel) in AGENTS.md "Versions and releases", the README install section, a new UPGRADING section and the `bump_version.py` docstring (FR-016) — `AGENTS.md`, `README.md`, `UPGRADING.md`, `scripts/bump_version.py`

## Phase 8 — Polish

- [x] T024 [kind:docs] [model:fast] [fallback:mid] Add the `[release-image]` capability ledger row (green, stage L1, the new tests' node ids, a note naming the held CI and release proofs) (FR-017) — `capabilities.toml`
- [x] T025 [kind:test] [model:mid] [fallback:premium] [intent:verify] [needs:T024] Final local proof: the full gate at 2 workers; `src/dkify` still 13,399 non-blank lines (SC-006); `.github/scripts/check-uv-pinned.py` passes; the three workflows parse; bounded end-to-end without the registry (`context`, `verify-reproducible` for both platforms, `build --load` and `smoke` for both, a `record` output that validates); exact-name cleanup; evidence recorded (SC-003, SC-006) — `.dk/specs/675-release-image/research/local-build.md`
- [x] T029 [kind:test] [needs:T025] [model:mid] [fallback:premium] Isolate the script tests from the CI environment: the `repo` fixture removes `GITHUB_REF`, `GITHUB_OUTPUT` and `GITHUB_REPOSITORY`, so a test that reads the ref from the commit passes on a GitHub runner, where `GITHUB_REF` is `refs/pull/<n>/merge` (first run of PR #748: `test_context_takes_the_ref_from_the_one_tag_at_the_commit` failed on all four Python versions) — `tests/unit/test_release_image_script.py`
- [ ] ⏸ T026 (deferred — needs-push: the image check runs only on a pushed pull request, and this feature's sessions never push) [US2] [intent:verify] Prove SC-002 on the PR: `image / build` green; a throwaway commit adding `RUN false` to `image/Dockerfile` turns it red and is then dropped; the package's version list gains no version during the PR's runs (count by digest: buildx children are untagged). Also prove cross-host reproducibility: the PR run's linux/amd64 digest equals a local `verify-reproducible --platform linux/amd64` of the same merge commit (`git fetch origin pull/<n>/merge`) — `.dk/specs/675-release-image/research/ci-evidence.md`
- [ ] ⏸ T027 (deferred — operator-sign-off: the release owner (Nick) cuts the first image release) [US1] [intent:verify] After the first release, record SC-001 (record → `--version` on amd64 and arm64), SC-003 (`reproduce` equal), SC-004 (`gh attestation verify` passes, and fails for a digest this repository did not build) and SC-005 (a re-dispatch leaves the tag's digest unchanged) — `.dk/specs/675-release-image/research/release-evidence.md`
- [x] T028 [US1] [intent:verify] Record the owner's answer; if refused, a follow-up row removes the `github-release` command, its workflow step and tests, and the doc lines from T022–T023 that promise a GitHub Release, and says where the record lives instead (run summary and artifact) — `.dk/specs/675-release-image/memory/context.md`

## Owner-selected artifact-only follow-up

- [ ] T030 [needs:T028,T029] [kind:code] [model:mid] [fallback:premium] Implement Nick’s 2026-10-21 Q1 artifact-only choice: remove the github-release CLI/helper, workflow step and obsolete creation tests; keep record/notes in the summary and 90-day artifact; reduce the release job contents permission to read while retaining registry/attestation grants. Restore the standing no-GitHub-Releases/no-wheel-assets rule and update all consumer/operator instructions and schema description without changing record fields. Add negative CLI and workflow fixtures rejecting release creation, write permissions, missing summary/record artifact and altered retention. Reset hooks.AGENT in the shared test fixture so in-process Codex hook state cannot leak into later Claude-session tests; preserve their assertions. Record focused evidence and the dated changelog entry; zero src/dkify changes. T027 stays held — `scripts/release_image.py`, `.github/workflows/release-image.yml`, `.github/workflows/tag-version.yml`, `tests/unit/test_release_image_publish.py`, `tests/unit/test_image_workflows.py`, `tests/conftest.py`, `AGENTS.md`, `README.md`, `UPGRADING.md`, `scripts/bump_version.py`, `image/README.md`, `schemas/dk.release-image.v1.json`, `capabilities.toml`, `.dk/specs/675-release-image/quickstart.md`, `.dk/specs/675-release-image/research/artifact-fallback.md`, `.dk/specs/675-release-image/memory/changelog.md`
