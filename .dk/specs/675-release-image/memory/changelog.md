# Changelog: 675-release-image

## 2026-10-21

- T031 fixes both guides' downloaded artifact path after final-head review: release-out/ is preserved alongside root-level SBOMs. Four actual guide commands fail on a temporary extracted layout before the fix and pass afterward, returning the sample reference. Workflow and core are unchanged; no actual release is claimed.

- T026 records successful PR818 CI/image, the same exact merge commit reproduced locally twice with the CI digest, PR819's RUN false failure and restored passing run, all platform smoke checks, an unchanged 251-digest registry set and exact-name cleanup. Restores bump_version.py executable mode identified in PR818 review; direct --help passes. T027's actual first release remains held.

- T028 records Nick’s artifact-only Q1 answer; its first full task verify passes. The standing GitHub Release/wheel-asset freeze remains.
- T030 removes release creation, reduces contents permission to read, and keeps the digest/notes in the summary and 90-day artifact. Both policy regressions fail before the fix; 95 focused checks pass afterward. Record fields and image publication/reproducibility/smoke/attestation contracts are preserved. T026 live proof and T027 first owner-requested release remain separate.
- The first T030 full gate exposed leaked hooks.AGENT state in an unrelated existing test. Its seeded reproduction fails before resetting the global in the shared fixture, with the original assertion retained. The failed attempt is preserved and the declared scope was expanded before starting again; the next verify is the second gate attempt across runs. Another session merged old #748; this work becomes a corrective PR, with publication temporarily paused.

## 2026-10-16

- **specify** (`/dk-auto`): spec written from DKOSPLAT-43's release-image half. Re-checked `origin/main` `f6212585`: no image workflow (only ci, runner-heartbeat, tag-version); the 3.x `build-runner.yaml` exists only on `release/3.0`/`release/2.x`. 5 stories, 17 FRs, 7 SCs.
- **spike**: two cacheless linux/arm64 builds of `f6212585` → `sha256:f6ced4f2d92a598b8370c5d115c48e6de8104b9797003fefc3023a7146c25f8c` both times (after replacing uv's local install, which wrote a timestamped `uv_cache.json`, and dropping the venv). Builder `dk675-spike` and image `dk675-spike:arm64` removed afterwards.
- **clarify** (`--auto`): 5 questions, all answered as assumptions (release notes location — owner sign-off; registry tags; trigger; reproducibility bar; platforms). No `Pending` item blocks planning.
- **plan**: `plan.md`, `research.md` (R0–R11), `data-model.md`, `contracts/` (release-image-cli, workflows, image), `quickstart.md`; decisions D017–D019 appended to `.dk/memory/decisions.md` (D015–D016 are feature 674's). Checked separately: `useradd` honours `SOURCE_DATE_EPOCH` (day 20739 vs today's 20742 without it); `dkify init` + `sync --check` exit 0 on a fresh repo and `sync --check` exits 1 after a render is deleted.
- **tasks**: 28 rows (25 to implement, 3 held: T026 needs a pushed PR, T027 the first release, T028 the owner's sign-off on the GitHub Release). `graph check` exit 0 (4 info), 18 waves, widest 3.
- **analyze** (`--fix`, 2 rounds): round 1 fixed three highs — A1 the release contract's `git fetch origin main` after a `persist-credentials: false` checkout (no credentials on an internal repo; `fetch-depth: 0` already brings `origin/main`); A2 the blanket `persist-credentials: false` invariant would have broken `tag-version.yml`'s tag push; A3 a claimed media-type split between the `oci` and `image` exporters — probed on BuildKit v0.33.1: not real (same index digest), downgraded to low, option kept explicit — plus mediums (builder lifecycle made one rule; FR-010 annotation test coverage) and lows. Round 2: no critical or high; `analysis.json` holds 1 medium (A4, owner sign-off), 5 low, 3 info.
