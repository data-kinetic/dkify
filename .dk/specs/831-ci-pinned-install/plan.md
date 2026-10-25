# Implementation plan: CI pinned install

**Feature**: `831-ci-pinned-install`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

`dkify init` writes the dkify commit CI installs into `dk.yml` itself (`DKIFY_COMMIT` and the checkout's literal `ref`), so the workflow, its reviewers and dk-os probe B3 read the pin in the text instead of from a step output. Every action is pinned to a commit; the install reuses the release image's hash-locked recipe from the pinned commit's own files; a failed dkify checkout ends in an `::error` naming `DKIFY_TOKEN`; `init` says the secret is needed. `.github/dkify.pin` stays (the platform templates read it), and the job refuses when it disagrees. The target template text is already proven by B3 and its install step ran end to end (research R1, R2).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12 (stdlib) for `scaffold.py`; GitHub Actions YAML and bash for the template |
| Primary dependencies | none new in dkify; the workflow uses actions/checkout v7.0.1, actions/setup-python v7.0.0, astral-sh/setup-uv v10.3.0 by commit, uv 0.12.23 by checksum |
| Storage | `.github/workflows/dk.yml`, `.github/dkify.pin` in the consumer repository (formats: `contracts/ci-template.md`) |
| Testing | pytest: `tests/acceptance/test_ci_template.py` (steps run under `bash -e` with a stub PATH, as B3 runs them), `tests/acceptance/test_init_sync.py` |
| Target platform | GitHub-hosted `ubuntu-latest` (x86-64) for the workflow; macOS and Linux for `init` |
| Performance goals | `init` unchanged in cost (one regex over a 6 KiB template); CI install about 10 s (trial 8.5 s) |
| Constraints | `CORE_LINES` 20,000 (18,397 used); no doctor code; no config key; B3 proven; the three fail-closed steps unchanged |

## Principles check

- **2 Verify before done**: the reproduction (`research/repro_825.py`, 4 red on main) becomes the test file's core; B3 is run on the final head (local proof row), not only on the draft.
- **3 Portable core**: the only core change is text rendering in `seed_ci`; no new subprocess.
- **5 Consumer contracts**: an existing `dk.yml` is never rewritten (`sync` never touches it, as today); `.github/dkify.pin` keeps its format and meaning; `doctor`'s `ci-pin-mismatch` reads the new line unchanged. Adoption is opt-in (UPGRADING.md).
- **Non-negotiable — truthful enforcement**: CI still never passes without having checked; the install now also refuses unhashed downloads and a pin disagreement.
- Tags: none active.

## Project structure

```
src/dkify/share/templates/github-ci.yml   the target text (contracts/ci-template.md)
src/dkify/scaffold.py                     seed_ci(): render DKIFY_COMMIT, pin-disagreement warning, unstamped warning, DKIFY_TOKEN note
tests/acceptance/test_ci_template.py      B3 mirror, pinned actions, hashed install, pin step, token step, install guards, render, template commit
tests/acceptance/test_init_sync.py        unchanged (unstamped seed == template still holds); checked by the gate
.github/uv-version.toml                   one comment line: the template installs the same uv with a checksum
GETTING_STARTED.md, UPGRADING.md, CHANGELOG.md, capabilities.toml
.dk/specs/831-ci-pinned-install/research/{baseline.md, red-first-T002.md, local-proof.md}
```

## Design

### Components

- **Template** (`github-ci.yml`) — exactly `contracts/ci-template.md`'s target text, with the template commit set to `git merge-base HEAD origin/main` when T004 runs (f87126ed or later; it must contain `containers/dkify/build-constraints.txt` and `uv.lock`). Steps: checkout (pinned) → `dkify pin` (validates `DKIFY_COMMIT`, refuses a disagreeing `.github/dkify.pin`) → `Check out dkify at the pinned commit` (`id: dkify-src`, literal `ref`) → `dkify could not be checked out` (`if: failure() && steps.dkify-src.outcome == 'failure'`, `::error` naming `DKIFY_TOKEN`) → setup-python 3.14 → setup-uv 0.12.23 + checksum, no cache → `Install dkify (pinned, hash-checked)` (HEAD check, build-constraints check, stamp `_build.json`, `uv build … --require-hashes`, `uv export --frozen`, venv, `pip --require-hashes`, `pip --no-index`, `pip check`, move the source out, venv bin to `GITHUB_PATH`) → the three unchanged steps.
- **`seed_ci`** (`scaffold.py:350-363`) — reads the template as text; `packaged` = the 40-hex after `DKIFY_COMMIT:`; `sha = build_sha() or packaged`; writes `text.replace(packaged, sha)`; writes `.github/dkify.pin` with `sha` when absent, else warns when the file does not contain `sha`; when unstamped, warns that `dk.yml` installs `packaged[:12]`, the packaged template's commit; always emits the `DKIFY_TOKEN` note (text in the contract). Everything through `emit.warn`, as today.

### Data model

`dk.yml` gains `jobs.check.env.DKIFY_COMMIT`; `.github/dkify.pin` unchanged (a comment line and the 40-hex commit), now also written by an unstamped `init` (the template commit).

### Interfaces

`dkify init` output: the token note always when `dk.yml` is written; the unstamped warning reworded; a pin-disagreement warning. No CLI flag, no config key.

### Error handling

All in the workflow, each an `::error title=dkify::` and exit 1: `DKIFY_COMMIT` not 40-hex; pin disagreement; checkout failure (names the token); checkout HEAD ≠ `DKIFY_COMMIT`; no build constraints at the pinned commit; any hash mismatch (uv/pip exit non-zero under `set -euo pipefail`).

## Testing strategy

| Requirement | Test (`tests/acceptance/test_ci_template.py`) | Gate |
|---|---|---|
| FR-003, FR-007 | `test_every_dkify_reference_before_the_check_is_immutable` (the B3 mirror from the reproduction, plus: no `run:` before the gate contains `data-kinetic/dkify` or `dkify check`), `test_dkify_comes_from_the_pinned_commit` (rewritten: checkout `ref` == `env.DKIFY_COMMIT`, both 40-hex, step order) | pytest |
| FR-006 | `test_every_action_is_pinned_to_a_commit` (with a tag comment) | pytest |
| FR-008 | `test_nothing_is_installed_without_a_hash` (no `uv tool install`; every `pip install` hashed or `--no-index`; `uv build` with the constraints and `--require-hashes`; `UV_PYTHON_DOWNLOADS: never`), `test_the_template_installs_the_repositorys_uv` (setup-uv `version` == `.github/uv-version.toml`; a 64-hex `checksum`; `enable-cache: false`) | pytest |
| FR-005 | `test_the_pin_step_refuses_a_disagreement` (parametrized: no pin file 0; `DKIFY_COMMIT=main` 1; agreeing pin 0; other commit 1 naming both; non-hex pin 1) | pytest |
| FR-001 | `test_a_failed_checkout_names_the_token` (the `if:` text; run with each `WHICH` value: exit 1, one `::error` naming `DKIFY_TOKEN` and "Contents: read"; the `WHICH` expression names both cases) | pytest |
| FR-009 | `test_the_install_refuses_an_unbuildable_commit` (a scratch `.dkify-src` git repo: HEAD ≠ `DKIFY_COMMIT` → "not the pinned commit"; HEAD = `DKIFY_COMMIT` without the constraints file → "cannot be built with every download hash-checked"; both before any `uv`, which a stub on PATH records as never called) | pytest |
| FR-010 | `test_the_template_commit_has_build_inputs` (`git cat-file -e <commit>:containers/dkify/build-constraints.txt` and `:uv.lock` in this repository; fails, never skips, when the commit is missing) | pytest |
| FR-004 | `test_init_pins_ci_to_its_own_commit` (extended: stamped `SHA`: both template-commit places in `dk.yml` say `SHA`, the template commit is gone, the pin says `SHA`, the rendered pin step passes), `test_init_writes_the_pin_or_says_why_not` (rewritten: unstamped: `dk.yml` == template, pin == template commit, stderr names its 12-hex prefix), `test_init_warns_when_the_pin_disagrees` | pytest |
| FR-002 | `test_init_says_ci_needs_the_token` (stderr names `DKIFY_TOKEN` and "Contents: read" when `dk.yml` is written; nothing when it already exists) | pytest |
| FR-011 | `test_core_line_budget`; `git diff <base> -- src/dkify/doctor.py src/dkify/config.py` empty; `test_doctor_reads_the_rendered_commit` (T002: `doctor.ci_findings` on a `dk.yml` rendered with another commit than the installed one gives one `ci-pin-mismatch`) | pytest, local proof |
| SC-001 | `dkos-harness prove B3 --target dkify --local <checkout>` → `proven` | local proof (not stored) |
| SC-003 | `research/install_step_trial.py` against the final template | local proof |

Red-first: new and rewritten behaviour tests `xfail(strict=True, raises=AssertionError)` until their code row; a control that passes when written (the three unchanged steps' tests, `test_init_sync`'s template equality) is committed unmarked.

## Rollout

One PR, closes #825. A consumer adopts by removing `dk.yml` (and `.github/dkify.pin`, or editing it to match) and running `dkify init --ci` with a dkify built from this PR's merge or later (UPGRADING.md). Existing `dk.yml` files keep working as they are. Reversal: revert; seeded files are the project's own.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-ci-pin-at-render: `init` writes the dkify commit into `dk.yml` (env and literal checkout ref); `.github/dkify.pin` kept and checked for agreement | B3 and readers see the pin in the text; platform templates keep their pin | run-time pin + a pin file in dkify (consumer `dk.yml` still moving); image digest (nothing published to consumers); drop the pin file (breaks platform templates) — research R5 |
| 2 | D-20261025-ci-hash-locked-install: CI builds dkify with the pinned commit's build constraints and installs from its lock with hashes, actions by commit, uv by checksum | dk-alchemy's direction; the recipe and hashes already exist in the pinned commit (release image) | `uv tool install` (unhashed); a consumer-side lock (another file to keep); `pip install git+…` (unhashed backend) |
| 3 | D-20261025-ci-token-diagnosis: diagnose a failed checkout after the fact, and `init` always prints the token note | no `data-kinetic/dkify` in a `run:` line (B3), no extra request on the happy path; the default token never reads it, even inside data-kinetic | `git ls-remote` pre-check; origin-based note |

## For Nick (the PR asks)

- **GitHub App instead of a PAT** (#825 suggests one). The `dkify-updater` App exists for the platform templates; using it for `dk.yml` means installing it on every consumer repository and on dkify, plus an App-token step. Options: (a) keep `DKIFY_TOKEN` (this PR; cost: one secret per org or repo); (b) add an optional App-token step later (one more pinned action; cost: an App install per consumer). **Ruled 2026-10-25 by Philipp (question UI): (a).** Consumers outside data-kinetic get their own read-only dkify token, one per client, revocable on its own. An App does not help outside organisations without a broker, and none is planned.
- **#859, the platform templates' same unpinned install**: both read `.github/dkify.pin` at run time and install with `uv tool install` (nothing writes the pin automatically, so no conflict with this PR). (a) A follow-up PR reusing this recipe (recommended: they are copied by hand, not seeded, and need their own owner review); (b) one more row here (bigger PR, one review).

## Risks

- A pinned commit older than 75c944f1 cannot be built with hashes: the job says so and to pin a newer one. Every commit an installed dkify ≥ this PR renders has the file.
- setup-python's interpreter download is not hash-checked by the workflow (residual, same trust as the pinned action; research R2).
- Upgrading edits three places (two in `dk.yml`, one pin file); the pin step names a disagreement, and `dkify init --force --ci` after deleting both files does it in one step.
