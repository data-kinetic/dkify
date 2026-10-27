# Tasks: 843-app-check-schema-per-pin

**Issues**: refs data-kinetic/dkify#871 (this fixes it fully once merged; the PR says Refs until then).

<!--
Planned on 2026-10-27 against origin/main aac4d8c5. Row grammar: `dkify path templates/tasks.md`.

One stage, one PR. Lanes: the code row on mid with premium as the fallback (one function, a table and a hash check; premium only if the exit-2 and pin-published branches go wrong twice); tests and the proof on mid; baseline and docs on fast with mid as the fallback.

Red-first: new tests carry `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T003: …")`. Core lines: estimate +22 on 18,542. Never edit `tests/acceptance/test_budgets.py`. No new dependency, flag or configuration key. Base is main: do not read, merge or touch the parked 859 branch or worktree (it edits `tests/unit/test_app_check.py` too; that merge comes later).

Gate: `uv run --frozen dkify task verify <T>` through the verify-slot wrapper. Never run `dkify sync` here.
-->

## Phase 1 — Setup

- [ ] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Record the baseline: `src/dkify`'s non-blank Python line count (18,542); that `uv run --frozen pytest -q -p no:cacheprovider tests/unit/test_app_check.py tests/unit/test_licensing.py` passes; and the reproduction on main (in a temporary project made with the `project` fixture idiom or a scratch directory outside the repo: `valid/dk-os-v1.1.toml` with no `.dk/platform/`, `dkify app check` exits 1 with `/database/needs/0/role_identifiers`; the same bytes with tag `platform-v9.9.9` exit 1; and the sha256 of the corpus v1.1.0 schema file `2c9be4e5…` against the `b36fbcc8…` the corpus `releases.json` lists for it) — `.dk/specs/843-app-check-schema-per-pin/research/baseline.md`

## Phase 2 — Red-first tests

- [ ] T002 [US1] [US2] [kind:test] [model:mid] [fallback:premium] Write the planted tests, red first, in `tests/unit/test_app_check.py` after `test_role_identifiers_validate_on_a_v1_1_0_pin_and_are_refused_on_a_v1_0_0_pin`, through `cli.main` in the `project` fixture (plan.md, Tests): `test_a_v1_1_0_app_is_accepted_without_committed_assets`, `test_an_unpackaged_tag_exits_2_and_says_how_to_pin`, `test_a_releases_asset_is_the_schema_after_its_sha256sums_check` and `test_an_asset_that_misses_its_sha256sums_is_not_used` carry the xfail marker; controls `test_the_same_bytes_pinned_to_v1_0_0_are_still_refused` and `test_a_committed_schema_still_wins` are unmarked and pass now. Each marked test reaches its failing point through an assertion on the exit code. Record the red run in `research/red-first-T002.md` (FR-001, FR-003, FR-004) — `tests/unit/test_app_check.py`, `.dk/specs/843-app-check-schema-per-pin/research/red-first-T002.md`

## Phase 3 — Code

- [ ] T003 [US1] [US2] [needs:T002] [kind:code] [model:mid] [fallback:premium] Choose the schema by the pin (plan.md, Design): copy the corpus file `tests/fixtures/dkav3-conformance/releases/platform-v1.1.0/dkav3.app.v1.schema.json` byte for byte to `src/dkify/share/contracts/platform-v1.1.0/` (cmp and sha `2c9be4e5…`); add `PACKAGED` and `schema_source()` and rework `cmd_check` in `app.py`; name the new file in `REUSE.toml`'s dkav3 grant and in `test_dkav3_imports_have_an_explicit_owner_authorized_grant` (keep the v1.0.0 hash assertion); check `THIRD_PARTY_NOTICES.md` and `docs/licensing-review.md` for a list of the vendored file and add the new one if they list it; add `test_the_packaged_schemas_are_their_pinned_ones`; remove T002's markers. Record the core count in the commit message (FR-001–FR-005) — `src/dkify/app.py`, `src/dkify/share/contracts/platform-v1.1.0/dkav3.app.v1.schema.json`, `REUSE.toml`, `tests/unit/test_licensing.py`, `tests/unit/test_app_check.py`, `THIRD_PARTY_NOTICES.md`, `docs/licensing-review.md`

## Phase 4 — Docs and proof

- [ ] T004 [kind:docs] [model:fast] [fallback:mid] Record the change: `CHANGELOG.md` `## Unreleased` one bullet (`dkify app check` validates against the schema of the release `[platform].tag` names: a committed `.dk/platform/` first, then a `--releases` asset that matches its SHA256SUMS, then the packaged platform-v1.0.0 or v1.1.0 schema; a tag none of them supplies exits 2 and says to run `dkify app pin` or upgrade dkify, instead of a false schema finding, #871); `capabilities.toml` an `[app-check-schema-per-pin]` row (status green, stage L13) with T002's test ids — `CHANGELOG.md`, `capabilities.toml`
- [ ] T005 [needs:T003,T004] [kind:test] [model:mid] [fallback:premium] [intent:verify] Local proof: `uv run --frozen dkify gates run` once through the verify-slot wrapper (the row's own verify is that run); `test_core_line_budget` and the measured delta against 18,542; the wheel carries the new file (`uv build --wheel` into a scratch directory outside the repo, list it, delete the scratch by exact name); the corpus tests and `test_licensing.py` pass; T002's four behaviour tests fail on an extract of aac4d8c5 and pass here — `.dk/specs/843-app-check-schema-per-pin/research/local-proof.md`
