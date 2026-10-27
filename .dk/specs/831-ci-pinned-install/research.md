# Research: CI pinned install

Planned 2026-10-25 against origin/main f87126ed (dkify 3.10.1). Line numbers are f87126ed's.

## R0 — What fails on main (the reproduction)

- `src/dkify/share/templates/github-ci.yml:34-40` reads `.github/dkify.pin` into the step output `steps.pin.outputs.sha`; `:42-49` checks out `data-kinetic/dkify` at `ref: ${{ steps.pin.outputs.sha }}` with `token: ${{ secrets.DKIFY_TOKEN || github.token }}`; `:51` `astral-sh/setup-uv@v6`; `:53-62` `uv tool install --quiet --python 3.14 ./.dkify-src`.
- The secret is already accepted (a50731d9, 13 Oct, so in the 3.8.1 of the report), but nothing says it is needed: with no secret the checkout uses `github.token`, which reads only the repository the workflow runs in, and git reports "Repository not found". dk-web-v3, inside data-kinetic, hit the same 404 (its own `dk.yml`, DKMKTG-44), so the note cannot be limited to other organisations.
- `uv tool install ./.dkify-src` resolves the build backend and PyYAML from the index with no hash; `--python 3.14` lets uv download an interpreter; actions are pinned by tag.
- `research/repro_825.py` (run as `tests/acceptance/test_repro_825.py`, deleted by exact name): 4 failed (`research/repro-825.log`): actions by tag; `uv tool install`; no `::error` naming `DKIFY_TOKEN`; checkout ref `${{ steps.pin.outputs.sha }}`.
- dk-os probe B3 on this checkout: `disproven` at `pinned-install` — "moving ref: data-kinetic/dkify@${{ steps.pin.outputs.sha }} (step pin exited 1)" (`research/b3-before.log`); every other assertion passes, planted disproven, control proven.

## R1 — How B3 judges `pinned-install` (dk-os `packages/harness/src/probes/b3-tags-ci.ts`, identical at dk-os origin/main 64319ec3)

- The tag step is the first step whose `run` matches `GATE_CALL` (`dkify … check`, not narrowed by `--tag`). Earlier `run:` text containing `dkify check` would be taken for the gate: our new steps must not contain it ("dkify checkout" is safe: `check\b` needs a word boundary).
- `dkifyRefs` (`:390-450`): an `actions/checkout@…` whose `with.repository` is `data-kinetic/dkify` contributes its `ref`: a literal 40-hex or `sha256:` digest is immutable; empty is "(default branch)"; a `${{ steps.<id>.outputs.<name> }}` is resolved by running step `<id>`'s script over a copy of the **dkify** tree (`resolveRef`, `:461-523`), where `.github/dkify.pin` does not exist, so the pin step exits 1 and the ref stays moving. That is why a pin file read at run time can never satisfy B3 against the template; the commit must be in the text.
- Every other step before the tag step contributes its `uses:` and its uncommented `run:` lines; `${{ … }}` becomes empty, `$VAR`/`${VAR}` expand from workflow, job and step `env` and simple assignments; each `data-kinetic/dkify` match must carry `@<40-hex>` or `@sha256:<64-hex>`, or it is moving. No match at all fails ("no dkify install before the check").
- So the target needs: the dkify checkout's `ref:` a literal 40-hex; no bare `data-kinetic/dkify` in earlier `run:` lines (the token error says "the dkify repository of data-kinetic"); no `dkify check` text before the gate. The target text in `contracts/ci-template.md` was run through the probe: **proven**, every assertion PASS (`research/b3-draft.log`).

## R2 — The hash-locked recipe already exists: the release image

`containers/dkify/Dockerfile:41-59` builds the wheel with `uv build --wheel --build-constraint containers/dkify/build-constraints.txt --require-hashes` (hatchling 1.32.4 and four dependencies, hashes, compiled for Python 3.14; added in 75c944f1 on 23 Oct, in f87126ed, in no release tag: v3.10.1 = f1e3e78e lacks it), exports runtime requirements with `uv export --frozen --no-dev --no-emit-project`, installs them with `pip --no-deps --require-hashes` and the wheel with `pip --no-deps --no-index`. CI can run the same recipe from the pinned commit's own files: no consumer-side lock.

- Trial (`research/recipe_trial.sh`, `research/recipe-trial.log`): f87126ed builds and installs in 8.5 s, `dkify 3.10.1 (f87126edc81f)`. The check catches: one changed hex digit in the hatchling hashes makes `uv build` exit 2 with Expected/Computed.
- The target install step itself, its `run:` read from the target template and run under `bash -e` with only python3 3.14 and uv 0.12.23 on PATH: exit 0, `dkify 3.10.1 (f87126edc81f)`, source moved out of the workspace (`research/install_step_trial.py`, `research/install-step-trial.log`). Its guards (wrong HEAD; no build constraints), the pin step's five cases and the token step behave as the contract says (same log).
- Interpreter: `actions/setup-python` 3.14 (the image's Python, which the constraints are compiled for), as dk-alchemy and B3's own control use it; uv `0.12.23` (`.github/uv-version.toml`) by `setup-uv` with `checksum` 9167d72b… (the release's `uv-x86_64-unknown-linux-gnu.tar.gz.sha256`, checked 2026-10-25) and `enable-cache: false`. Residual: setup-python fetches the interpreter from its own manifest, unhashed by us; it is the same trust as the pinned action and as the B3 control.
- Action commits checked against GitHub tags on 2026-10-25: checkout v7.0.1 `3d3c42e5aac5ba805825da76410c181273ba90b1`, setup-python v7.0.0 `5fda3b95a4ea91299a34e894583c3862153e4b97`, setup-uv v10.3.0 `1c37ad07a6a961277cf70c0d37d6f313000f5884` — the commits dk-alchemy's workflows and the B3 control pin.

## R3 — Who reads the pin

- `scaffold.seed_ci` (`scaffold.py:350-363`) writes the template verbatim and `.github/dkify.pin` with `build_sha()`, or warns when unstamped and writes no pin (so today an unstamped `init` seeds a job that fails).
- `doctor.ci_findings` (`doctor.py:91-112`) collects 40-hex values from `dkify.pin` and from lines naming `data-kinetic/dkify` or `dkify@`; an action's `uses: …@<sha>` never matches. The new `DKIFY_COMMIT: <sha>  # the data-kinetic/dkify commit …` line is read the same way: no doctor change.
- `platform-compat.yml:36-46` and `platform-pin-update.yml:58-69` read `.github/dkify.pin` (copied by hand per docs/dkify-updater-app.md; their own unpinned install is #859, open, not routed here). Keeping the pin file keeps them working; the job refuses a disagreement.
- Tests: `tests/acceptance/test_ci_template.py` (5 tests; `test_dkify_comes_from_the_pinned_commit` asserts the step-output ref and `test_init_writes_the_pin_or_says_why_not` asserts no pin when unstamped: both change); `tests/acceptance/test_init_sync.py:321-334` asserts the seeded `dk.yml` equals the template (still true: tests run unstamped); `tests/acceptance/test_attribution_hook.py:78-84` reads the attribution step (unchanged).
- Docs: GETTING_STARTED.md:89; UPGRADING.md:3, `### CI` 107-122, :167; `capabilities.toml` `[ci-workflow]` (397-409).

## R4 — Core lines

18,397 of 20,000 on f87126ed. The template is not core (`share/`). `seed_ci` grows by about 9 lines (read text, find the template commit, replace, pin-disagreement warning, unstamped warning reworded, the token note). Estimate +9.

## R5 — Options considered for the pin (D-20261025-ci-pin-at-render)

| Option | B3 | Cost | Forfeits |
|---|---|---|---|
| **A. Render the commit into `dk.yml` at `init`; keep `.github/dkify.pin`, refuse disagreement (chosen)** | proven against the template (and every rendered `dk.yml`) | ~9 core lines; upgrading edits two places in `dk.yml` plus the pin file; the template carries a real commit a test keeps buildable | single-file bumps |
| B. Keep the run-time pin step, add `.github/dkify.pin` to the dkify repository so B3's resolver finds it | proven only against the template; a consumer `dk.yml` still has a moving `${{ }}` ref | 0 core lines | B3's intent (the ref in the text); a fake pin file in dkify that `doctor` would read as a CI pin |
| C. A sha256 image digest (`ghcr.io/data-kinetic/dkify@sha256:…`), as dk-alchemy's principle-tags job | proven (B3 control shape) | needs a published image per pin and registry access for every consumer; nothing is published to consumers while the release freeze holds (UPGRADING.md:3) | works only once images are published to consumers |
| D. Drop `.github/dkify.pin` | proven | breaks platform templates and docs/dkify-updater-app.md | the shared pin |
