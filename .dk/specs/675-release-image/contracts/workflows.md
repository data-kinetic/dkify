# Contract: the image workflows

Three files: `image.yml` (new: every PR and every push to `main`), `release-image.yml` (new: release tags), `tag-version.yml` (changed: starts the release). `ci.yml`, `runner-heartbeat.yml` and the seeded consumer template `src/dkify/share/templates/github-ci.yml` do not change.

## Invariants for all three files (FR-014, SC-007)

- Every `uses:` is `owner/repo@<40-hex commit>  # vX.Y.Z` (pins in `research.md` R10). No tag or branch refs.
- `runs-on: ubuntu-latest`, literally: these jobs need Docker or the GitHub API, and the trinity pool (`vars.CI_RUNNER`) has no Docker socket.
- No `secrets.*` other than `secrets.GITHUB_TOKEN`/`github.token`. No new repository or organisation secret.
- Every job has `timeout-minutes`.
- Checkout uses `persist-credentials: false` in `image.yml` and `release-image.yml`. `tag-version.yml` keeps the default (`true`): its `git push origin "v$v"` uses the checkout's credentials, and that does not change.
- Values from the event reach shell steps through `env:`, never by `${{ }}` inside a `run:` script.

## `image.yml` — build and smoke, never publish (US2, FR-008, FR-009)

| | |
|---|---|
| `name` | `image` |
| `on` | `pull_request:` (no `branches`, `paths` or `types` filter) and `push: branches: [main]` |
| workflow `permissions` | exactly `contents: read`; no job-level `permissions` |
| `concurrency` | `group: ${{ github.workflow }}-${{ github.ref }}`, `cancel-in-progress: ${{ github.event_name == 'pull_request' }}` (as `ci.yml`) |

One job, `build`, `timeout-minutes: 30`:

1. `actions/checkout` (`fetch-depth: 0`, `persist-credentials: false`).
2. `python3 scripts/release_image.py context` → `version`, `commit`, `binfmt` outputs.
3. `docker/setup-qemu-action` with `image: ${{ steps.context.outputs.binfmt }}`, `platforms: arm64`, `cache-image: false`.
4. `verify-reproducible --platform linux/amd64 --keep-builder dkify-image-ci`.
5. `build --platform linux/amd64 --load dkify:ci-amd64 --builder dkify-image-ci`, then `smoke --image dkify:ci-amd64 --platform linux/amd64 --version … --commit …`.
6. The same for `linux/arm64` (`dkify:ci-arm64`).
7. `cleanup --builder dkify-image-ci` (`if: always()`).

Must never contain: `docker login`, `login-action`, `--push`, `push-by-digest`, `publish`, `packages: write`, `id-token`, `attestations`. A test fails on each (planted).

## `release-image.yml` — publish a release tag (US1, US3, US4)

| | |
|---|---|
| `name` | `release-image` |
| `on` | `push: tags: ['v*']` and `workflow_dispatch:` (no inputs: the ref is the tag, chosen with `--ref`) |
| workflow `permissions` | exactly `contents: read` |
| `concurrency` | `group: release-image-${{ github.ref }}`, `cancel-in-progress: false` |

One job, `release`, `timeout-minutes: 60`, job `permissions` exactly: `contents: read` (source checkout), `packages: write` (push), `id-token: write` + `attestations: write` + `artifact-metadata: write` (attestations).

Steps, in this order; any failure stops the run, and nothing that follows a failed step runs:

1. `actions/checkout` (`ref: ${{ github.ref }}`, `fetch-depth: 0`, `persist-credentials: false`). `fetch-depth: 0` fetches every branch into `refs/remotes/origin/*`, so `origin/main` is present for step 2. There is no separate `git fetch`: with `persist-credentials: false` it would have no credentials for this internal repository and fail.
2. `context --release` → refuses (exit 2) a branch ref, a tag ≠ version, a commit not on `main`, a tree without `image/Dockerfile` (FR-004).
3. `docker/setup-qemu-action` (pinned binfmt, `arm64`).
4. `verify-reproducible --platform linux/amd64,linux/arm64 --keep-builder dkify-image-release` → `digest` (FR-012). Unequal → red, nothing pushed.
5. For each platform: `build --load` from the kept builder, then `smoke` (FR-009, before publishing).
6. `docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin` with the token from `env: TOKEN: ${{ secrets.GITHUB_TOKEN }}`, never on a command line.
7. `publish --expect <digest> --tag <tag> --tag <commit> --builder dkify-image-release` (FR-003, push by digest, then tag; never moves a tag).
8. For each platform: `smoke --image ghcr.io/data-kinetic/dkify@<digest>` (the published bits).
9. `platforms --image ghcr.io/data-kinetic/dkify@<digest>` → `amd64`, `arm64`.
10. `actions/attest` (provenance): `subject-name: ghcr.io/data-kinetic/dkify`, `subject-digest: <digest>`, `push-to-registry: true` (FR-011).
11. For each platform: `anchore/sbom-action` (`image: ghcr.io/data-kinetic/dkify@<platform digest>`, `format: spdx-json`, `syft-version: v1.52.0`, `output-file`, `upload-artifact: false`, `upload-release-assets: false`), then `actions/attest` with `sbom-path`, `subject-digest: <platform digest>`, `push-to-registry: true`.
12. `record … --summary "$GITHUB_STEP_SUMMARY"` with every digest, the attestation URLs (`attestation-url` outputs) and the run URL (FR-005).
13. `actions/upload-artifact` (`image.json`, `notes.md`, both SBOMs; `retention-days: 90`).
14. No GitHub Release step or release asset. The preceding artifact contains `image.json`, `notes.md` and the SBOMs for 90 days, and the record step appends the notes/digest to the run summary.
15. `cleanup --builder dkify-image-release` (`if: always()`).

The only tags passed to `publish` are the tag and the commit: no `latest`, no `X.Y`, no `X` (a test fails on any other `--tag`).

## `tag-version.yml` — start the release (FR-004)

Changes, nothing else:

- `actions/checkout@v4` → pinned SHA with `# v7.0.1` (the file joins the SHA-pin check).
- Job `permissions`: `contents: write` (as now) plus `actions: write`.
- The tag step writes `created=true` to `$GITHUB_OUTPUT` only when it pushed a new tag (the "already tagged" path writes `created=false` and still exits 0).
- A new last step, `if: steps.tag.outputs.created == 'true'`: `gh workflow run release-image.yml --ref "v$VERSION" -R "$GITHUB_REPOSITORY"` with `GH_TOKEN: ${{ github.token }}` in `env:`, and a log line naming the run to watch.
- The header comment says a release now also publishes the image, the run summary and a 90-day record artifact (FR-016).

## Manual operations (documented in `image/README.md`)

- Retry a release: `gh workflow run release-image.yml --ref vX.Y.Z` (idempotent by FR-003 and `publish`).
- A tag pushed by a person starts `release-image.yml` through `push: tags`.
