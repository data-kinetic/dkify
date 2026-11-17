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

The source is prepared for public distribution: the README, quickstart, product docs, license metadata and a
security policy are in place, and the package metadata is PyPI-shaped. The repository is still private until the owner
makes the visibility change; the evidence and the remaining checks are in [the licensing review](docs/licensing-review.md).

- [ ] **Owner:** make the repository public and confirm branch protection.
- [ ] **Owner:** complete the contributor/history review and the final-image component notice review recorded in
      `docs/licensing-review.md`.
- [ ] Decide the wheel/PyPI policy; the container image and the tagged source are the current release artifacts.
- [ ] Keep publishing through `publish-dkify`. The publish pushes with a token and bypasses branch protection, so
      record the dispatch (ref, split sha) in its run summary: a rule without an audit trail behind it is worse than none.
- [ ] Confirm `tag-version` and `release-image` have the credentials they need from a fresh runner.
