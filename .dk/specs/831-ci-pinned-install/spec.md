# Feature specification: CI pinned install

**Feature**: `831-ci-pinned-install`   **Branch**: `831-ci-pinned-install`   **Created**: 2026-10-25
**Input**: data-kinetic/dkify#825 (feedback incident, dkify 3.8.1, 2026-10-20): the `dk.yml` that `dkify init` writes checks out the private `data-kinetic/dkify` with the default `GITHUB_TOKEN`; in a repository outside that organisation (no-hype-ai/tumeke-infra-stack) it fails "Repository not found" on every PR; expected a token secret (`DKIFY_TOKEN`, or a GitHub App). Philipp's brief adds: make the fix compatible with dk-alchemy's direction — a pinned ref and no unpinned network install, not only the token. The coordinator adds (2026-10-25): dk-os harness probe B3 (`tags-ci`, target `src/dkify/share/templates/github-ci.yml`) is disproven on f87126ed at `pinned-install` ("moving ref: data-kinetic/dkify@${{ steps.pin.outputs.sha }} (step pin exited 1)"); the template must carry a pinned ref resolved at render time, with no moving `${{ }}` ref and no unpinned network install, and `dkos-harness prove B3` turning proven is the acceptance check DKOSPLAT-50 needs. no product change (this repository has no `.dk/model/`).

## User scenarios

### US1 — A missing token is named, not "Repository not found" (P1)

A project outside data-kinetic adopts dkify; its first PR runs `dk.yml`. Today the dkify checkout falls back to `GITHUB_TOKEN`, which cannot read the private repository, and the job fails with git's "Repository not found" and nothing about what to set.

**Why this priority**: it is the reported failure: every PR red, cause invisible.

**Independent test**: run the template's failure step as GitHub would after a failed dkify checkout, with and without a `DKIFY_TOKEN` secret.

**Acceptance scenarios**:

1. **Given** no `DKIFY_TOKEN` secret and a dkify checkout that fails, **When** the job continues to its failure step, **Then** it prints a GitHub `::error` that names `DKIFY_TOKEN`, says the default token was used, and says what the token needs (Contents: read on the dkify repository).
2. **Given** a `DKIFY_TOKEN` that cannot read the repository, **When** the checkout fails, **Then** the error says `DKIFY_TOKEN` was used and could not read it.
3. **Given** a checkout that succeeds, **When** the job runs, **Then** the failure step does not run.
4. **Given** `dkify init --ci`, **When** it writes `dk.yml`, **Then** it says that CI needs a `DKIFY_TOKEN` secret while the dkify repository is private: the default token cannot read it from any other repository, in data-kinetic too (dk-web-v3's own `dk.yml` records the HTTP 404).

### US2 — The workflow names the dkify commit it installs, in its own text (P1)

The dkify commit CI installs is written into `dk.yml` when `dkify init` renders it, and every action the workflow uses is pinned to a commit. A reader, a reviewer and the dk-os B3 probe can all see the pinned commit without running a step.

**Why this priority**: B3 is disproven today, and DKOSPLAT-50 needs it proven; dk-alchemy has moved its own CI to commit-pinned actions.

**Independent test**: read the template and a rendered `dk.yml`; run `dkos-harness prove B3 --target dkify --local <checkout>`.

**Acceptance scenarios**:

1. **Given** the packaged template, **When** it is read, **Then** the dkify checkout's `ref` is a 40-hex commit, no `run` line before the check names the dkify repository without an immutable reference, and every `uses:` is pinned to a 40-hex commit.
2. **Given** an installed dkify built from commit C, **When** `dkify init --ci` renders `dk.yml`, **Then** the workflow installs C (the checkout's `ref` and the job's `DKIFY_COMMIT` both say C) and `.github/dkify.pin` names C.
3. **Given** a dkify with no build commit (run from a source checkout), **When** `init` renders `dk.yml`, **Then** it keeps the template's commit, writes the same commit to `.github/dkify.pin`, and says CI installs that commit, not this build.
4. **Given** `.github/dkify.pin` naming a commit other than `DKIFY_COMMIT`, **When** the job runs, **Then** it fails before any install, naming both.
5. **Given** this repository at the feature's head, **When** `dkos-harness prove B3 --target dkify --local <checkout>` runs, **Then** the verdict is `proven` (every assertion PASS, planted disproven, control proven).

### US3 — Nothing is installed without a hash (P1)

The install builds dkify from the pinned commit with its hash-locked build backend and installs its runtime dependencies from its lock with hashes, the way the release image does.

**Why this priority**: dk-alchemy's direction (no unpinned network install); today `uv tool install ./.dkify-src` resolves PyYAML and the build backend from the index with no hash check.

**Independent test**: read the install step; run its script locally against the template's commit.

**Acceptance scenarios**:

1. **Given** the install step, **When** it runs, **Then** every `pip install` line has `--require-hashes` or `--no-index`, the wheel build uses the pinned commit's `containers/dkify/build-constraints.txt` with `--require-hashes`, `uv tool install` is gone, and uv itself is a pinned version with a checksum.
2. **Given** a pinned commit without `containers/dkify/build-constraints.txt`, **When** the step runs, **Then** it fails with an error saying the commit cannot be built with hashes and to pin a newer one.
3. **Given** the template's commit, **When** the step's script runs locally in a scratch directory, **Then** `dkify --version` prints that commit's version.

### Edge cases

- A dkify repository that becomes public: `GITHUB_TOKEN` reads it, the checkout succeeds, no secret is needed; nothing changes in the template.
- A runner that is not x86-64 Linux: the uv checksum is for `uv-x86_64-unknown-linux-gnu`; the template states `runs-on: ubuntu-latest` and says so in a comment.
- A project that copied the template by hand: it installs the template's commit, a real dkify commit with its build inputs; the pin step still checks `.github/dkify.pin` agreement.
- An existing `dk.yml`: never rewritten by `sync`; UPGRADING.md says how to take the new one.

## Requirements

### Functional requirements

- **FR-001**: After a failed dkify checkout, the workflow MUST print a GitHub `::error` naming `DKIFY_TOKEN`, which token was used, and the access it needs, and fail. *(US1)*
- **FR-002**: `dkify init` MUST say, when it writes `dk.yml`, that CI needs a `DKIFY_TOKEN` secret while the dkify repository is private. *(US1)*
- **FR-003**: The template MUST name the dkify commit as a literal 40-hex value on the dkify checkout's `ref` and in the job's `DKIFY_COMMIT`, with no `${{ }}` expression in that `ref`. *(US2)*
- **FR-004**: `dkify init` MUST render the installing dkify's build commit into every occurrence of the template's commit, and write the same commit to `.github/dkify.pin` when that file does not exist; without a build commit it MUST keep the template's commit and say so. *(US2)*
- **FR-005**: The workflow MUST fail before installing when `DKIFY_COMMIT` is not 40-hex or `.github/dkify.pin` exists and names another commit. *(US2)*
- **FR-006**: Every `uses:` in the template MUST be pinned to a 40-hex commit with its tag in a comment. *(US2)*
- **FR-007**: No `run` line before the check MAY name the dkify repository without an immutable reference (the B3 rule). *(US2)*
- **FR-008**: The install MUST build the wheel with the pinned commit's hashed build constraints, install runtime dependencies from its lock with `--require-hashes --no-deps`, install the wheel with `--no-index --no-deps`, run `pip check`, and use a pinned uv version with its checksum. *(US3)*
- **FR-009**: The install MUST fail with a clear error when the pinned commit lacks `containers/dkify/build-constraints.txt`. *(US3)*
- **FR-010**: The packaged template's own commit MUST be a commit of this repository that contains `containers/dkify/build-constraints.txt` and `uv.lock`. *(US2, US3)*
- **FR-011**: No doctor code; no configuration key; `src/dkify` within `CORE_LINES`; doctor's existing `ci-pin-mismatch` finding keeps reading the rendered commit. *(all)*

### Key entities

- **Template commit**: the 40-hex dkify commit written into the packaged template, replaced at render.
- **DKIFY_COMMIT**: the job-level value every step compares against.

## Success criteria

- **SC-001**: `dkos-harness prove B3 --target dkify --local <checkout of the feature head>` exits 0 with `proven`; on f87126ed it is `disproven` at `pinned-install` (`research/b3-before.log`); the contract's target text is already `proven` in a scratch repository (`research/b3-draft.log`). Run locally, not stored in CI.
- **SC-002**: The four reproduction tests (`research/repro_825.py`) pass; on f87126ed all four fail (`research/repro-825.log`).
- **SC-003**: The install step's script, run locally against the template's commit, installs a working `dkify` (version printed) with every download hash-checked.
- **SC-004**: `src/dkify` within `CORE_LINES`; the full configured gate passes.

## Assumptions

- A pinned ref "resolved at render time" means `dkify init` writes the commit into the workflow text; `.github/dkify.pin` stays as the shared pin the platform templates read (`platform-compat.yml`, `platform-pin-update.yml`, docs/dkify-updater-app.md), and the job refuses a disagreement instead of trusting either silently.
- Actions are pinned to the same commits dk-alchemy pins (checkout v7.0.1 `3d3c42e5…`, setup-python v7.0.0 `5fda3b95…`, setup-uv v10.3.0 `1c37ad07…`), checked against the GitHub tags on 2026-10-25; uv 0.12.23 (the version `.github/uv-version.toml` pins) with the release's sha256 for `uv-x86_64-unknown-linux-gnu.tar.gz`.
- The GitHub App alternative named in #825 is not built here: the `dkify-updater` App exists for the platform templates, but using it for `dk.yml` means installing it on every consumer repository and on the dkify repository. Philipp ruled on 2026-10-25 to keep `DKIFY_TOKEN`, one read-only token per client (plan.md).
- The same unpinned pattern in the platform templates is #859 (open, not routed here); this feature does not change them.

## Clarifications

### Session 2026-10-25

- Q: Keep `.github/dkify.pin`? → A: Keep writing it, and make the job fail when it disagrees with `DKIFY_COMMIT`. (source: assumption) Other dkify workflows read it; dropping it would break their documented setup.
- Q: Which commit does the packaged template carry? → A: The commit this feature's branch is based on when the template row runs (it has the build inputs since 75c944f1); a test checks it contains them. (source: assumption) No release tag has `build-constraints.txt` yet, and every real `init` replaces it with its own build commit.
- Q: Probe the token with `git ls-remote` before the checkout, or diagnose after? → A: Diagnose after, in a step that runs only when the checkout failed. (source: assumption) A pre-check needs the repository URL in a `run` line, which B3 counts as a moving reference, and doubles the network calls on the happy path.
- Q: Print the `DKIFY_TOKEN` note only outside data-kinetic? → A: Always, once, when `init` writes `dk.yml`. (source: assumption) The default token reads only its own repository; dk-web-v3, inside data-kinetic, needed the secret too (its `dk.yml`, DKMKTG-44). An origin test would be wrong and cost lines.
- Q: Build with uv or pip? → A: uv, exactly the release image's recipe (`uv build --build-constraint … --require-hashes`, `uv export --frozen`), then pip with hashes. (source: assumption) It reuses the hashes the pinned commit already carries; no consumer-side lock to maintain.
