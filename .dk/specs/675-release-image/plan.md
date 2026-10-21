# Implementation plan: a reproducible, attested dkify release image on GHCR, proven on every pull request

**Feature**: `675-release-image`   **Spec**: `spec.md`   **Date**: 2026-10-16

## Summary

A multi-stage `image/Dockerfile` builds dkify's wheel from the tag's tracked files and installs it, with hash-checked dependencies, into a digest-pinned `python:3.14-slim`, adding `git` from a dated Debian snapshot. Every input is pinned and every timestamp comes from the commit, so two cacheless builds give the same digest; a spike proved it on 2026-10-16 (`research.md` R1). One stdlib script, `scripts/release_image.py`, is the only build entry point (context, build, reproducibility check, smoke, publish, record, local reproduce), so CI and a person rebuilding a tag run the same commands. `image.yml` builds and smokes both platforms on every PR and push to `main` without credentials. `release-image.yml`, dispatched on the tag by `tag-version.yml` (a `GITHUB_TOKEN` tag push starts nothing else), proves reproducibility, smokes, pushes by digest, tags `vX.Y.Z` and the commit, re-smokes the published bits, attests provenance and per-platform SBOMs, and writes the digest to the run summary and a 90-day artifact containing the notes and a `dk.release-image.v1` record. No line of `src/dkify` changes.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (the script runs on the runner's `python3`; the image runs Python 3.14.8) ; Dockerfile (frontend 1.27.1); GitHub Actions YAML |
| Primary dependencies | Docker + buildx ≥ 0.13 (client), BuildKit v0.33.1 (pinned, `docker-container` driver), QEMU binfmt (pinned), `git`; actions: checkout, setup-qemu, attest, sbom-action, upload-artifact (SHA-pinned, R10) |
| Storage | GHCR package `ghcr.io/data-kinetic/dkify` (existing); 90-day workflow artifacts; GitHub attestation store |
| Testing | `uv run pytest` — new unit tests in `tests/unit/`; Docker-dependent proof runs in CI (`image.yml`) and by hand (`quickstart.md`), never inside pytest |
| Target platform | `linux/amd64`, `linux/arm64` images; GitHub-hosted `ubuntu-latest` runners |
| Performance goals | PR image job ≤ 15 min; release ≤ 30 min from tag to image (SC-001); spike: 60–140 s per platform build on 2 CPUs |
| Constraints | zero core lines (CORE_LINES 13,500; 13,399 used); no new secrets; actions pinned by SHA; no push, PR or Plane write by this feature's sessions; shared machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2`, one bounded Docker build at a time, exact-name cleanup |

No `NEEDS RESEARCH` remains: R0–R11 in `research.md`.

## Principles check

1. **Plan before code** — this plan; 28 rows in `tasks.md` (25 to implement, 3 held for a pushed PR, the first release and the owner's sign-off).
2. **Verify before done** — every code row has a test row; Docker behaviour is proven by a bounded local build (T008, T025) and by CI on the PR; release-only behaviour (SC-001, SC-003 published, SC-004, SC-005) is held as operator-run rows rather than ticked unproven.
3. **Small, reviewable changes** — one script grown command by command, each with its tests; stages map to US2 → US1 → US3/US4 → US5 (`stage-status.md` after `/dk-stage init`).
4. **Say what you could not do** — rows needing a pushed branch or a real release are `⏸` with the reason and the exact commands.
5. **Leave the tree clean** — the script removes its temp contexts and builders by exact name; tests use temp git repos and a stub `docker`/`gh` on `PATH`, never the real `~/.dk`, Docker or the registry.

Repository conventions (AGENTS.md): stdlib only and no new dependency (the script uses `tomllib`, `json`, `subprocess`, `tempfile`, `zipfile`); writes via temp-then-`os.replace`; exit codes 0/1/2; tests in `tests/unit/`; commits by the attribution rule. `proc.run()` is for dkify's core, which this script is not part of (it imports nothing from `dkify`, so it also runs on a runner that has not installed it). No principle tags are active.

## Project structure

```
image/
  Dockerfile                    # NEW the release image: frontend, base, uv and snapshot pinned; wheel built with hashed
                                #     build constraints; system pip install; uid 10001, HOME 1777, safe.directory; labels
  Dockerfile.dockerignore       # NEW allowlist: pyproject.toml, uv.lock, README.md, src/, image/build-constraints.txt
  build-constraints.txt         # NEW hatchling + deps, == versions with --hash (uv pip compile --generate-hashes)
  builder.toml                  # NEW BuildKit and binfmt images by digest (read from the archived tree by the script)
  README.md                     # NEW consumer + operator guide: pin, run, install wheel, verify, DK-OS, dk-alchemy-v3,
                                #     release owner steps, retry, reproduce, move a pin
scripts/
  release_image.py              # NEW the one build entry point (contracts/release-image-cli.md)
  bump_version.py               # CHANGED docstring only: what a release produces (FR-016)
schemas/
  dk.release-image.v1.json      # NEW release record schema (data-model.md)
.github/workflows/
  image.yml                     # NEW PR + main: reproducibility (amd64), build + smoke both platforms, never push
  release-image.yml             # NEW release tags: check, reproduce, smoke, publish, re-smoke, attest, record, artifact
  tag-version.yml               # CHANGED dispatch release-image on the new tag; checkout SHA-pinned; actions: write
tests/unit/
  test_image_definition.py      # NEW Dockerfile/dockerignore/constraints/builder pins + planted violations
  test_release_image_script.py  # NEW context/build/verify-reproducible/smoke/reproduce/cleanup with stub docker + temp repos
  test_release_image_publish.py # NEW publish/platforms/record + the schema, with stub docker
  test_image_workflows.py       # NEW SHA pins, permissions, triggers, no push on PR, dispatch, attest steps + planted
capabilities.toml               # CHANGED [release-image] row
AGENTS.md                       # CHANGED "Versions and releases" (outside the dk:generated block)
README.md                       # CHANGED Install section: the image as a way to pin
UPGRADING.md                    # CHANGED "The release image" section
.dk/memory/decisions.md         # CHANGED D017–D019 (written during planning, committed with the plan)
```

## Design

### Components

- **`image/Dockerfile`** — three stages from `research/spike.Dockerfile`, with the spike's two drift fixes and R2's home fix:
  - `os` (base + `apt-get --snapshot "$DEBIAN_SNAPSHOT"` `git ca-certificates`, cleanup, `groupadd`/`useradd` 10001 with `ARG SOURCE_DATE_EPOCH`, `chmod 1777 /home/dkify`, `git config --system --add safe.directory '*'`);
  - `build` (uv from the pinned image; writes `src/dkify/_build.json` exactly as `install.sh` does, `{"sha": "…", "ref": "…"}`; `uv build --wheel --build-constraint image/build-constraints.txt --require-hashes`; `uv export --frozen --no-dev --no-emit-project`);
  - final `FROM os` (`ARG SOURCE_DATE_EPOCH`; wheel to `/dkify/dist/`; `pip install --no-deps --require-hashes -r` from a bind mount; `pip install --no-deps --no-index` the wheel; `ENV HOME`; OCI `LABEL`s from `DKIFY_*` args; `USER 10001:10001`; `WORKDIR /workspace`; `ENTRYPOINT ["dkify"]`, `CMD ["--help"]`).
  Depends on: `image/build-constraints.txt`, `uv.lock`, `pyproject.toml`, `src/`.
- **`scripts/release_image.py`** — the CLI in `contracts/release-image-cli.md`: `context`, `build`, `verify-reproducible`, `smoke`, `publish`, `platforms`, `record`, `reproduce`, `cleanup`. Internals: `_archive(commit) -> Path` (git archive to temp), `_pins(tree) -> dict` (`image/builder.toml`), `_builder(name, pins, cpuset)` / `_remove_builder(name)`, `_buildx(...) -> digest`, `_resolve(ref) -> digest | None`, `_emit(result)` (stdout JSON + `GITHUB_OUTPUT`). Depends on `git`, `docker`.
- **`image.yml`, `release-image.yml`, `tag-version.yml`** — `contracts/workflows.md`.
- **`schemas/dk.release-image.v1.json`** — `data-model.md`.
- **Docs** — `image/README.md` is the single home of consumer and operator steps (FR-013, FR-015); README, UPGRADING and AGENTS.md point to it and state what a release produces (FR-016).

### Data model

`data-model.md`: the `dk.release-image.v1` record, the release notes, the pinned inputs.

### Interfaces

- CLI: `contracts/release-image-cli.md`.
- Workflows (events in, images/attestations/releases out): `contracts/workflows.md`.
- The image itself (what consumers may rely on): `contracts/image.md`.
- The release record: `schemas/dk.release-image.v1.json` + `data-model.md`.

### Error handling

| Edge case (spec) | Handling |
|---|---|
| Tag pushed by `GITHUB_TOKEN` | `tag-version.yml` dispatches `release-image.yml --ref vX.Y.Z` when it created the tag |
| Tag pushed by a person | `push: tags: ['v*']` |
| Tag ≠ version, commit not on `main`, branch ref, no `image/Dockerfile` | `context --release` exit 2 with the reason; nothing built |
| Image for the tag exists | `publish`: same digest → no push, success; other digest → exit 1, nothing pushed |
| Two runs for one tag | `concurrency: release-image-<ref>`, `cancel-in-progress: false` |
| Registry/attestation failure mid-run | red run; re-dispatch the tag: `publish` is idempotent, `record` writes the artifact and summary after the same digest is verified |
| Snapshot archive unreachable | `apt-get` fails the build; no fallback source exists in the Dockerfile |
| arm64 build/smoke fails | the step fails before `publish` |
| Pushed digest ≠ reproduced digest | `publish` pushes by digest first and refuses to tag (exit 1) |
| Fork PR | `image.yml` holds `contents: read` only and no secrets |
| 3.x images in the package | only `vX.Y.Z` and `main` commits are ever tagged; `publish` refuses to move any existing tag |
| Pipe swallowing a failure | `smoke` runs each check as its own `docker run`, no pipelines; workflow steps use `set -euo pipefail` |

## Testing strategy

| Test | Proves | Level / gate |
|---|---|---|
| `tests/unit/test_image_definition.py` | FR-006/007/010/012 inputs: `# syntax` and every `FROM`/`*_IMAGE` digest-pinned; uv version = `.github/uv-version.toml`; every `apt-get` uses `--snapshot` with a dated `DEBIAN_SNAPSHOT`; build constraints all `==` + `--hash`; `uv build --require-hashes`; pip `--require-hashes`; `ARG SOURCE_DATE_EPOCH` in every stage that installs; labels present; `USER` non-root; dockerignore is an allowlist that excludes `_build.json`; `builder.toml` digest-pinned. **Planted**: each rule run on a mutated copy must fail (SC-007). | unit, pytest gate |
| `tests/unit/test_release_image_script.py` | FR-004 (`context --release` refusals in temp repos: branch, tag≠version, off-main, no Dockerfile, older tag), FR-012/013 (build argv: pinned builder from the archived tree, `--provenance=false --sbom=false`, `oci-mediatypes=true,rewrite-timestamp=true` on every `oci`/push output (so the reproduced and pushed manifests cannot differ by media type), `SOURCE_DATE_EPOCH`, build args, the index description annotation on multi-platform builds only (FR-010); context excludes an untracked file; `verify-reproducible` exit 1 on unequal stub digests; builders removed by exact name), FR-009 (`smoke`: each check fails on its stub fault — wrong version line, non-zero init, uid 0, two wheels, wrong sha in `_build.json` — and all checks run), `reproduce`, `cleanup`. Stub `docker` on `PATH` records argv and plays scripted results. | unit, pytest gate |
| `tests/unit/test_release_image_publish.py` | FR-003 (`publish`: existing same digest → no push; other digest → exit 1, no push; absent → push-by-digest then `imagetools create`; pushed digest ≠ expected → no tag), `platforms` (ignores attestation manifests), FR-005 (`record` output validates against `schemas/dk.release-image.v1.json`; notes contain the reference and the verify command; malformed input exit 2); retired release-creation CLI is refused. Stub `docker`. | unit, pytest gate |
| `tests/unit/test_image_workflows.py` | FR-014 (every `uses:` in the three files 40-hex pinned with a version comment), FR-008 (`image.yml`: triggers unfiltered, `contents: read` only, no login/push/write grants, `ubuntu-latest`), FR-004 (`release-image.yml` triggers, concurrency; `tag-version.yml` dispatch guarded by `created == 'true'`, `actions: write`), FR-003 (only tag + commit passed to `publish`), FR-011 (attest steps with `push-to-registry`, exact job grant set, no `secrets.*` beyond `GITHUB_TOKEN`). **Planted**: each rule on a mutated YAML must fail. | unit, pytest gate |
| `tests/test_capabilities.py` (existing) | FR-017: the new `[release-image]` row's tests exist | unit, pytest gate |
| `tests/test_uv_pin.py` (existing) | the new workflows add no unpinned `setup-uv` | unit, pytest gate |
| `tests/acceptance/test_budgets.py::test_core_line_budget` (existing) | SC-006: `src/dkify` unchanged | acceptance, pytest gate |
| T008, T025 local runs | the Dockerfile and script work for real: `verify-reproducible` (arm64, native), build + smoke both platforms, bounded | manual, evidence in `research/` |
| `image.yml` on the PR (⏸ T026) | SC-002: green on the PR; red with a planted failing step; zero registry versions from PR runs | CI, after push |
| First release (⏸ operator) | SC-001, SC-003 (published = reproduced), SC-004, SC-005 | CI + operator |

Gate runs on this machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>` (the configured gate is `pytest -n auto`; the variable bounds `auto` without changing the gate).

## Rollout

1. Merge (one PR; owner chose the artifact-only Q1 fallback on 2026-10-21). From then on, `image.yml` runs on every PR and push to `main`. Nothing is published.
2. The release owner (Nick) bumps (`uv run scripts/bump_version.py patch --pr`), merges; `tag-version.yml` tags and dispatches; `release-image.yml` publishes. That is the first image.
3. Operator steps (`image/README.md`): grant dk-alchemy-v3 read on the package; confirm DK-OS's `ghcr-secret` identity can pull; optionally make `image / build` a required check.

Reversal: delete `release-image.yml` and the dispatch step (a published image and its tags stay; tags are never moved, a version can be deleted in the package settings by an admin). No data migration, no flag.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D017) | Release image lives in `image/`, `scripts/release_image.py` and two new workflows; zero core lines | CORE_LINES has 101 lines free and feature 674 needs up to 95; a build tool is not dkify's runtime | a `dkify image` command in core (budget, startup imports) |
| 2 (D018) | Bit-for-bit reproducibility, enforced before publish and on PRs (amd64) | the spike proved it; makes "built from the tag" checkable (R1, R11) | inputs-pinned only (unchecked claim) |
| 3 | System pip install, no venv | uv writes a timestamped `uv_cache.json` for a local wheel; venv `_virtualenv.pyc` is timestamp-mode (R1) | uv install into a venv; deleting files after install (rewrites RECORD) |
| 4 (D019) | Start the release by dispatch on the tag ref from `tag-version.yml`; also `push: tags` | `GITHUB_TOKEN` pushes start nothing; provenance must name the tag (R4) | `workflow_call` from tag-version (ref = main); `workflow_run`; a PAT |
| 5 | One hosted job per workflow; arm64 by QEMU | trinity has no Docker; ~2 hosted jobs for the org (R5) | native arm64 matrix + index merge |
| 6 | Push by digest, then tag via `imagetools create`; refuse to move a tag | a mismatch never reaches a tag; GHCR does not enforce immutability (R7) | push with tags (a wrong digest would be tagged first) |
| 7 | Tags `vX.Y.Z` + commit only | DA-15, DK-OS B3 (R7) | `latest`, `X.Y` |
| 8 | Attest with `actions/attest` (provenance on index, SBOM per platform), SBOM by `anchore/sbom-action`; no BuildKit attestations | keeps the index reproducible; per-platform SBOMs are accurate (R6) | BuildKit `--sbom/--provenance`; one amd64 SBOM on the index |
| 9 | Run summary plus 90-day `release-image-record` artifact, no GitHub Release | Owner selected the artifact-only fallback on 2026-10-21; the release freeze stands | notes-only GitHub Release; orphan branch |
| 10 | The script, not docker/* actions, runs every build and login | CI and a local rebuild run the same commands; fewer pins (R10) | `docker/build-push-action` + `metadata-action` |
| 11 | Pins for BuildKit and binfmt in `image/builder.toml`, read from the archived tree | a newer script rebuilds an old tag with that tag's pins | constants in the script |
| 12 | Smoke = version, help, non-root, init + `sync --check` as default user and uid 1001, wheel depot | exercises share, renderer, git, home; `sync --check` proven to fail (R3) | `dkify doctor`, `--help` alone |
| 13 | Keep the `/dkify/dist/` wheel depot | DK-OS B3's control and dk-alchemy's workflow copy the wheel from there; gates need the project's toolchain | CLI only |
| 14 | SHA-pin check covers the three image workflows; `ci.yml` untouched | brief scope; `ci.yml`'s floating tags are reported | repo-wide enforcement now |

D017–D019 are appended to `.dk/memory/decisions.md` (D015–D016 are taken by feature 674 on `674-memory-hygiene`; whichever merges second resolves a one-hunk append conflict at the end of the file).

## Risks

- **snapshot.debian.org rate limits or outages** fail a PR or release build — retry the job; the PR job's runs are cancellable; a persistent outage is reported, never routed around with a live mirror (that would break FR-012).
- **QEMU arm64 time** pushes the release past 30 min — measured in T025 and on the PR; if so, move arm64 to a native `ubuntu-24.04-arm` job (R5), a planned change, not a scope cut.
- **Artifact expiry** — the record artifact lasts 90 days; consumers retain the downloaded record alongside their pin. Digest tags and attestations remain the image/provenance references. No JSON release asset is promised.
- **GHCR package access for the new workflow** — the package was created by this repository's workflow, so `GITHUB_TOKEN` with `packages: write` can push; if the package's "Manage Actions access" was edited, the first release fails at push: operator step in `image/README.md`.
- **Enterprise Cloud required for attestations** on an internal repository — `INTERNAL` visibility implies an enterprise; if attest fails with a plan error, the release stops before `record` and the operator is told (no silent skip).
- **`docker buildx imagetools create` with one source** re-pushing a manifest instead of copying — the script re-resolves every tag and refuses a different digest.
- **Base image CVEs** — no scan gate (spec assumption); SBOM attestations let consumers scan; moving the base digest is a documented operator step.
- **Feature 674 also appends to `decisions.md`** — numbering is disjoint; expect one trivial merge conflict.

## Owner-selected fallback (2026-10-21)

T028 records Nick’s artifact-only answer. T030 removes the release-creation CLI/step/tests and updates all live contracts/docs, preserving record/schema, summary, 90-day artifact, image verification and attestations. T026 then proves the refreshed PR, its planted build failure, zero registry versions and cross-host digest. T027 remains deferred until the owner starts a release.
