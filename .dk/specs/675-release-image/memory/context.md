# Feature memory: 675-release-image

Short-lived context for this feature, read at the start of every session that works on it. Keep it under a page: facts a new session needs, not a diary. The changelog (`changelog.md`) is the diary.

## Key constraints

- **No core lines.** Nothing under `src/dkify/` changes (CORE_LINES 13,500; 13,399 used on 2026-10-16, and feature 674 on another branch takes up to 95 of the rest). Everything lives in `image/`, `scripts/`, `.github/workflows/`, `schemas/`, `tests/` and docs.
- **Stdlib-only scripts** (Python ≥ 3.12, the runner's `python3`); tests in `tests/unit/` under `uv run pytest`. Local test runs at 2 workers (`-n 2`): shared machine.
- **Actions pinned by full commit SHA** with a version comment in every workflow this feature creates or changes; `ci.yml` is not changed.
- **No new secrets.** Only `GITHUB_TOKEN` and the job's OIDC identity.
- **Never push, open a PR or write to Plane** from this feature's sessions. Cutting the first image release is Nick's operator step.
- **Docker locally**: one bounded build at a time (a `docker-container` builder with `cpuset-cpus=0-1`), removed by exact name afterwards.
- No principle tags are active in this repo (`check.require_tags = false`): its rules are its tests.

## Important context

- `tag-version.yml` pushes `vX.Y.Z` with `GITHUB_TOKEN`; such a push starts no workflow. The release workflow is started by a dispatch on the tag ref from `tag-version.yml` (plus `push: tags` and manual dispatch).
- Release tags are immutable by ruleset `24096332` ("release tags: immutable": no update, no deletion). `main` has no branch protection and no required checks.
- `ghcr.io/data-kinetic/dkify` exists (private, linked to this repo) with 251 versions of the 3.x runner image, each tagged with a 40-hex `release/3.0`/`release/2.x` commit. Leave them alone.
- Consumers: DK-OS (cluster pull secret `ghcr-secret`, reflected into namespaces) and dk-alchemy-v3 (CI). DK-OS probe B3 accepts only 40-hex commits or `sha256:` digests; its control workflow copies `/dkify/dist/*.whl` out of the image and pip-installs it — keep that path.
- Spike 2026-10-16 (`research.md` R1, `research/spike.Dockerfile`): bit-for-bit reproducible with apt `--snapshot`, `rewrite-timestamp=true`, `SOURCE_DATE_EPOCH` = commit time, base pip installing into the system site-packages (uv's local installs write a timestamped `uv_cache.json`), pip's checked-hash bytecode. An arbitrary uid needs a writable `HOME`.
- AGENTS.md's "no wheels and no GitHub releases" rule remains. On 2026-10-21 Nick answered Q1: “Keep the rule: artifact-only fallback (Recommended)”. T030 removes GitHub Release creation; records and notes stay in the 90-day artifact and run summary. Decision: D-20261021-release-image-artifact-only. Merge authorization does not cut a release; T027 stays held for the first owner-requested image release.

- Analyze findings that shape implementation: the release job relies on `fetch-depth: 0` for `origin/main` (no separate fetch: `persist-credentials: false`); `tag-version.yml` keeps its default checkout credentials (its tag push needs them); a builder named by `--builder` is the caller's and only `cleanup` removes it; `oci-mediatypes=true,rewrite-timestamp=true` on every `oci`/push output.
- Gate on this machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>` (the gate is `pytest -n auto`; do not change it).

## Open questions

- [x] Q1 answered by Nick on 2026-10-21: artifact-only fallback. No GitHub Release or wheel release assets; `release-image-record` lasts 90 days and the run summary carries the digest/notes. Preserve a downloaded record with each consumer pin.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Research and spike evidence: `research.md`, `research/`
- Blockers: `memory/blockers.md`
