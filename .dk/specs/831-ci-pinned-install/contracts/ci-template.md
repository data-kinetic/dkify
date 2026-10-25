# Contract: the seeded CI workflow (`src/dkify/share/templates/github-ci.yml` → `.github/workflows/dk.yml`)

Consumers: every project `dkify init --ci` seeds; dk-os harness probe B3 `tags-ci` (`packages/harness/src/probes/b3-tags-ci.ts`), which reads this template from a dkify checkout; `doctor.ci_findings` (`ci-pin-mismatch`), which reads the rendered `dk.yml`.

## Invariants (1-6 and 8 are tests in `tests/acceptance/test_ci_template.py`)

1. **One commit, written in the text.** The job's `env.DKIFY_COMMIT` is a literal 40-hex commit, and the dkify checkout (`id: dkify-src`, `repository: data-kinetic/dkify`) has `ref:` equal to it, literally: no `${{ }}` in that `ref`. The `DKIFY_COMMIT` line carries the text `data-kinetic/dkify` in its comment, so `doctor`'s `ci-pin-mismatch` reads it unchanged.
2. **B3 `pinned-install`.** Before the step that runs `dkify check`, no uncommented `run:` line contains `data-kinetic/dkify` (stricter than B3, which accepts one with an immutable `@<40-hex>`); and no earlier `run:` contains the text `dkify check` (B3 takes the first such step as the gate).
3. **Actions pinned.** Every `uses:` is `owner/repo@<40-hex>` with its tag in a trailing comment.
4. **Nothing unhashed.** No `uv tool install`, no `pip install` without `--require-hashes` or `--no-index`; the wheel is built with `--build-constraint containers/dkify/build-constraints.txt --require-hashes`; `UV_PYTHON_DOWNLOADS=never`; setup-uv has `version` equal to `.github/uv-version.toml`'s `required-version`, a `checksum`, and `enable-cache: false`.
5. **Pin agreement.** The `dkify pin` step fails when `DKIFY_COMMIT` is not 40-hex, or `.github/dkify.pin` exists and its first 40-hex line is absent or differs; it passes when the file is absent.
6. **The token is named.** A step with `if: failure() && steps.dkify-src.outcome == 'failure'` prints one `::error` naming `DKIFY_TOKEN`, the token used (`WHICH`), and "Contents: read", and exits 1.
7. **Fail closed, unchanged.** The `dkify is installed`, `dkify check` and `dkify attribution` steps are byte-identical to f87126ed's (checked by T003's diff and by the existing step tests in this file and `tests/acceptance/test_attribution_hook.py`, not by a new test).
8. **Render.** `scaffold.seed_ci` replaces every occurrence of the template's `DKIFY_COMMIT` value with `build_sha()`; unstamped, it writes the template unchanged.

## Target text

The template from its first line through the install step; the template commit shown is f87126ed (the build row writes the merge-base of its branch with `origin/main`). Steps from `dkify is installed` onward are f87126ed's lines 64-92, unchanged. This exact text is proven by B3 (`research/b3-draft.log`) and its install step ran end to end (`research/install-step-trial.log`).

```yaml
# dkify check — written by `dkify init`. Runs on every pull request (no branch or path
# filter: a filtered required check never reports, and the PR waits forever) and on push
# to main. It catches what agent hooks cannot: shell edits, untrusted sessions, agents
# with no hook surface. It never passes without having checked:
# - dkify is built from one data-kinetic/dkify commit, DKIFY_COMMIT below, which `dkify init`
#   wrote as its own build; never from a branch, which would change what checks this project
#   without a change to it. Every action is pinned to a commit and every download is checked
#   against a hash (that commit's build constraints and uv.lock). To upgrade, change the commit
#   in DKIFY_COMMIT, in the dkify checkout's ref and in .github/dkify.pin; a value that is not
#   a 40-hex commit, or two that disagree, fails the job.
# - While data-kinetic/dkify is private, a repository outside data-kinetic needs the secret
#   DKIFY_TOKEN: a fine-grained token with Contents: read on it. Without it the checkout fails
#   and the job says which secret to set.
# - "dkify check" passes only on a PASS for its tags leg: a run that enforced no tag is not a
#   pass, even from a pinned dkify that reports it as SKIP. A project with no tags on purpose
#   sets check.require_tags = false in .dk/config.toml.
name: dkify

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  check:
    runs-on: ubuntu-latest  # x86-64 Linux: the uv checksum below is for that build
    timeout-minutes: 15
    env:
      DKIFY_COMMIT: f87126edc81f9fc31cc3d2fceb76e8b1929f1d22  # the data-kinetic/dkify commit this job installs
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          fetch-depth: 0

      - name: dkify pin
        run: |
          set -euo pipefail
          printf '%s\n' "$DKIFY_COMMIT" | grep -Eqx '[0-9a-f]{40}' \
            || { echo "::error title=dkify::DKIFY_COMMIT in dk.yml is not a 40-hex dkify commit; refusing to install a moving ref"; exit 1; }
          if [ -e .github/dkify.pin ]; then
            pin=$(grep -Ex '[0-9a-f]{40}' .github/dkify.pin | head -n 1 || true)
            [ "$pin" = "$DKIFY_COMMIT" ] \
              || { echo "::error title=dkify::.github/dkify.pin names ${pin:-no 40-hex commit} but dk.yml installs $DKIFY_COMMIT; make them agree"; exit 1; }
          fi

      - name: Check out dkify at the pinned commit
        id: dkify-src
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          repository: data-kinetic/dkify
          ref: f87126edc81f9fc31cc3d2fceb76e8b1929f1d22  # DKIFY_COMMIT: dkify init writes both
          path: .dkify-src
          token: ${{ secrets.DKIFY_TOKEN || github.token }}
          persist-credentials: false

      - name: dkify could not be checked out
        if: failure() && steps.dkify-src.outcome == 'failure'
        env:
          WHICH: ${{ secrets.DKIFY_TOKEN != '' && 'the DKIFY_TOKEN secret, which cannot read it' || 'the default GITHUB_TOKEN, because no DKIFY_TOKEN secret is available to this run (a fork PR gets none)' }}
        run: |
          echo "::error title=dkify::could not check out the dkify repository of data-kinetic at $DKIFY_COMMIT with $WHICH. While that repository is private, set the repository secret DKIFY_TOKEN to a fine-grained token with Contents: read on it; never commit its value."
          exit 1

      - uses: actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97  # v7.0.0
        with:
          python-version: "3.14"  # the release image's Python; the build constraints are compiled for it

      - uses: astral-sh/setup-uv@1c37ad07a6a961277cf70c0d37d6f313000f5884  # v10.3.0
        with:
          version: "0.12.23"
          checksum: 9167d72b3319674b6303c4cbe071854bba13ebdf3d76b1a7cbdc175471fb66d6  # uv-x86_64-unknown-linux-gnu.tar.gz
          enable-cache: false

      - name: Install dkify (pinned, hash-checked)
        env:
          UV_PYTHON_DOWNLOADS: never
          UV_NO_CACHE: "1"
        run: |
          set -euo pipefail
          src=.dkify-src dist="${RUNNER_TEMP}/dkify-dist" venv="${RUNNER_TEMP}/dkify-venv"
          [ "$(git -C "$src" rev-parse HEAD)" = "$DKIFY_COMMIT" ] || { echo "::error title=dkify::the dkify checkout is not the pinned commit $DKIFY_COMMIT"; exit 1; }
          [ -f "$src/containers/dkify/build-constraints.txt" ] \
            || { echo "::error title=dkify::dkify $DKIFY_COMMIT has no containers/dkify/build-constraints.txt, so it cannot be built with every download hash-checked; pin a newer commit"; exit 1; }
          printf '{"sha": "%s", "ref": "%s"}\n' "$DKIFY_COMMIT" "$DKIFY_COMMIT" > "$src/src/dkify/_build.json"
          (cd "$src" && uv build --wheel --python "$(command -v python3)" --out-dir "$dist" \
              --build-constraint containers/dkify/build-constraints.txt --require-hashes \
            && uv export --frozen --no-dev --no-emit-project --format requirements-txt -o "$dist/requirements.txt")
          python3 -m venv "$venv"
          "$venv/bin/pip" install --disable-pip-version-check --no-deps --require-hashes -r "$dist/requirements.txt"
          "$venv/bin/pip" install --disable-pip-version-check --no-deps --no-index "$dist"/dkify-*.whl
          "$venv/bin/pip" check
          mv "$src" "${RUNNER_TEMP}/dkify-src"
          echo "$venv/bin" >> "$GITHUB_PATH"
      # dkify is installed, dkify check, dkify attribution: unchanged
```

## Render (`dkify init`)

| Situation | `dk.yml` | `.github/dkify.pin` | Message |
|---|---|---|---|
| installed dkify, build commit C | every template commit → C | written with C if absent | the `DKIFY_TOKEN` note |
| unstamped (source checkout) | the template unchanged | written with the template commit if absent | "this dkify has no build commit …, so dk.yml installs <sha12>, the packaged template's commit" + the note |
| `.github/dkify.pin` exists and names another commit | as above | left alone | "… names <old12>, dk.yml installs <new12>: the job fails until they agree" + the note |
| `dk.yml` exists | untouched (as today) | untouched | none |

The note: "`dk.yml` checks out dkify's private repository: set a repository or organisation secret DKIFY_TOKEN (a fine-grained token with Contents: read on data-kinetic/dkify); without it the first run fails and names the secret."
