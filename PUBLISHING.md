# Publishing

`data-kinetic/dkify` is the standalone repository for the dkify CLI. It is **generated** from
`data-kinetic/dk/packages/py/dkify` and must never be edited by hand — a hand edit there is lost on
the next publish, and the publish refuses to run when the trees have diverged.

## Where the code lives

| Surface | Role |
| --- | --- |
| `data-kinetic/dk`, `packages/py/dkify` | source of truth: code, tests, docs, this file |
| `data-kinetic/dkify` | published tree, its own tags (`vX.Y.Z`), its own CI and image |
| `.github/workflows/publish-dkify.yml` in the monorepo | the only supported way to move code from one to the other |

The split keeps history: `git subtree split -P packages/py/dkify` replays every commit that touched
the package, so `git log`, `git blame` and `git bisect` in the standalone repo name the same changes.
`publish-dkify.yml` also verifies that the requested `ref` is an ancestor of `origin/main` before splitting
(`git merge-base --is-ancestor`), so unmerged or feature-branch commits are never published.

## Clean squashed public initial commit (before flipping visibility to public)

`data-kinetic/dkify` was cut over to a **single clean squashed public baseline** on 2026-12-23: old
branches and tags were removed before the visibility flip, and the published tree contains only the
scrubbed `packages/py/dkify` content. The cutover used:

```bash
# Run from a clean clone of data-kinetic/dkify at the published, scrubbed release tree:
git checkout --orphan public-main
git add -A
git commit -m "chore: initial public release of dkify v3.26.0 (MIT / MIT-0)"
git branch -M public-main main
# Owner action: push to the fresh public repository (or force-push before opening visibility),
# verify no old tags/branches remain reachable, and then flip visibility to public.
```

> **Publishing after the cutover:** `data-kinetic/dkify` is public and its `main` starts at an orphan clean
> baseline. Dispatch `publish-dkify` with `sync_mode=1`; it takes the split tree, fetches the public
> `main`, appends one snapshot commit parented on it, and pushes that commit instead of replaying
> pre-scrub monorepo ancestors.

## Publishing a release

1. Bump `version` in `packages/py/dkify/pyproject.toml` and move `CHANGELOG.md` — in the monorepo,
   through review. The version is the release: there is no separate release branch.
2. Run **`publish-dkify`** (Actions → publish-dkify → Run workflow) with `ref` = the 40-hex commit on
   `main` you intend to publish. `dry_run=1` performs every check and pushes nothing.
3. The job splits, builds the split tree in isolation, asserts `dkify --version` reports the reviewed
   version, refuses a non-fast-forward, and pushes `main`.
4. The standalone repo then does the rest by itself: `tag-version` tags `vX.Y.Z` (annotated, authored
   by `Dkify by Data Kinetic`) and dispatches `release-image`, which builds and smokes
   `ghcr.io/data-kinetic/dkify`.

Nothing downstream changes until a consumer bumps its pin.

## The consumer contract

Projects pin this repo by 40-hex commit in `.github/dkify.pin` and install exactly that commit:

```bash
printf '{"sha": "%s", "ref": "%s", "repository": "%s"}\n' "$SHA" "$SHA" data-kinetic/dkify \
  > src/dkify/_build.json
uv tool install --python 3.14 <checkout>
dkify --version    # dkify <version> (<sha prefix>) — the stamp proves which build enforced the gate
```

That `_build.json` stamp is why `dkify --version` can name a commit: without it the binary reports `?`,
and a gate that cannot name the build that passed it is not evidence.

## Publication status

`data-kinetic/dkify` is public at [github.com/data-kinetic/dkify](https://github.com/data-kinetic/dkify) with a clean
orphan baseline and branch protection. The README, quickstart, product docs, license metadata and security policy
are in place, and the package metadata is PyPI-shaped. The evidence and remaining checks are in
[the licensing review](docs/licensing-review.md).

- [x] **Owner:** made the repository public with branch protection on 2026-12-23.
- [ ] **Owner:** complete the contributor/history review and the final-image component notice review recorded in
      `docs/licensing-review.md`.
- [ ] Decide the wheel/PyPI policy; the container image and the tagged source are the current release artifacts.
- [x] Keep publishing through `publish-dkify`. `sync_mode=1` publishes onto the clean public `main` and records the
      dispatch run; verified for `v3.26.2`.
- [x] Confirm `tag-version` and `release-image` have the credentials they need from a fresh runner; both succeeded
      for `v3.26.2`.
