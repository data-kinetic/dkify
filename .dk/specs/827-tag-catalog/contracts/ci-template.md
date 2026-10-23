# Contract: the shipped CI workflow templates

Owner: dkify. Consumers: projects `dkify init` seeds a `dk.yml` into from now on, and projects that copy
`platform-compat.yml` or `platform-pin-update.yml` (`docs/dkify-updater-app.md`). A template is copied into a
project once and is the project's own after that: `scaffold.seed_ci` writes `dk.yml` only when it is missing and
`dkify sync` never rewrites it. So a changed template reaches new projects only; UPGRADING gives existing projects the
exact edit (the check step, the cache input, the pins) to make in their own workflow.

## `github-ci.yml` (rendered as `.github/workflows/dk.yml`)

- **One check step, no step condition** (D064: dkify decides the mode):
  ```yaml
  - name: dkify check
    env:
      BASE: ${{ github.event.pull_request.base.sha }}
    run: |
      set -euo pipefail
      dkify check --format github --changed --base "${BASE:-}" | tee "${RUNNER_TEMP}/dkify-check.txt"
      grep -Eq '^PASS +tags( |$)|^SKIP +tags .*check\.require_tags = false' "${RUNNER_TEMP}/dkify-check.txt" \
        || { echo "::error title=dkify check::no tag ran, so nothing was enforced; …"; exit 1; }
  ```
  On a push `BASE` is empty, the event is `push`, and the run is full. With the default `check.pr_mode = "full"`
  every run is full, exactly as in 3.10.
- **Actions pinned by commit:** `actions/checkout` and `astral-sh/setup-uv` as `@<40-hex>  # vX.Y.Z`. The shas are
  resolved at implementation time from the tags named in the comment (`gh api repos/<owner>/<repo>/git/ref/tags/<tag>`,
  dereferenced to the commit) and recorded in the row's verification note.
- **Tool cache:** `astral-sh/setup-uv` with `enable-cache: true` and `cache-dependency-glob: .github/dkify.pin`.
- The header comment documents `check.pr_mode` (`full` | `docs` | `affected`), that a push to the default branch is
  always full, and how a test step records proof (`dkify proof run --junit … -- <test command>` in the same job,
  before `dkify check`).
- Unchanged: the pin step, the install from the pinned commit, the attribution step (its `run:` block stays
  byte-identical to dkify's own `ci.yml`, which `tests/acceptance/test_attribution_hook.py` holds).

## `platform-compat.yml`, `platform-pin-update.yml`

Every `uses:` pinned the same way (`actions/checkout`, `astral-sh/setup-uv`, `actions/upload-artifact`,
`actions/create-github-app-token`). Nothing else changes in them here (dkify#859's other points stay open).

## Proof that the templates pass ACTPIN@1

A test runs the shipped ACTPIN@1 entry over a temporary tree holding the three templates under
`.github/workflows/` and requires PASS; a planted copy with one `@v4` ref requires FAIL.

## dkify's own CI (`.github/workflows/ci.yml`)

Both `astral-sh/setup-uv` steps (test and attribution jobs) gain `enable-cache: true`; the version-file input stays,
so `.github/scripts/check-uv-pinned.py` keeps passing. dkify's own actions are not pinned by sha here (dkify does
not enable ACTPIN on itself).
