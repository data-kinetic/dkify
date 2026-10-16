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
- AGENTS.md says "no wheels and no GitHub releases" (owner, 2026-10-05); this feature assumes an image release may create a notes-only GitHub Release (spec Clarifications Q1). **Owner sign-off before merge.**

- Analyze findings that shape implementation: the release job relies on `fetch-depth: 0` for `origin/main` (no separate fetch: `persist-credentials: false`); `tag-version.yml` keeps its default checkout credentials (its tag push needs them); a builder named by `--builder` is the caller's and only `cleanup` removes it; `oci-mediatypes=true,rewrite-timestamp=true` on every `oci`/push output.
- Gate on this machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>` (the gate is `pytest -n auto`; do not change it).

## Open questions

- [ ] May an image release create a GitHub Release (notes + `image.json`, no wheel)? — the release owner (Nick); asked in the PR as an operator sign-off. Fallback is in spec Clarifications Q1.

## Pointers

- Spec: `spec.md` · Plan: `plan.md` · Tasks: `tasks.md` · Stages: `stage-status.md`
- Research and spike evidence: `research.md`, `research/`
- Blockers: `memory/blockers.md`
