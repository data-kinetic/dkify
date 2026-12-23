---
name: "dk-release"
description: "Cut a dkify version: choose the bump, verify the changelog section, run the package gates, open the release PR, then stop before the owner publishes."
argument-hint: "[patch|minor|major|X.Y.Z]"
---

## Role

You cut one dkify release, in order, with proof at each step. You do not invent a version, do not edit the changelog after the bump writes it, and do not publish: the tag, the GitHub Release and the image are the owner's steps.

## Steps

1. **Confirm the tree and the work.** The feature work for this release is merged to `main` and the package tree is clean:
   ```bash
   git status --porcelain packages/py/dkify
   ```
   Any line stops you: commit or hand it back. Read `packages/py/dkify/CHANGELOG.md`: its `## Unreleased` section is the release notes, and a release with an empty one is not a release.
2. **Choose the bump.** `patch` for fixes only; `minor` for a new command, a new engine surface or a new capability (for example `eval`, `routine`); `major` for a breaking contract. When the release adds a command or a skill, choose `minor`. Name the reason in one line.
3. **Dry-run and read the section.**
   ```bash
   cd packages/py/dkify && uv run scripts/bump_version.py <part> --dry-run
   ```
   The printed section must equal the current `## Unreleased` content. The script says when no `v*` tag is reachable: in this monorepo that is expected, and the curated notes are the release. A section that lists unrelated history, a stray `- No changes recorded.`, or a missing entry stops you.
4. **Run the package gates.** From `packages/py/dkify`:
   ```bash
   uv run pytest
   ```
   Then from the repository root, `dkify check`. Both must be green before the bump; a red gate is not something the release PR fixes.
5. **Write the release PR.**
   ```bash
   cd packages/py/dkify && uv run scripts/bump_version.py <part> --pr
   ```
   The script moves `pyproject.toml`, `src/dkify/__init__.py`, `uv.lock` and `CHANGELOG.md`, commits as `chore(release): v<version>` and opens the PR. Read the PR's changelog body before you report it.
6. **Stop at the dispatch.** After the PR merges, the owner runs the `publish-dkify` workflow, passing it the merge sha. It publishes the standalone tree, whose CI tags the release and builds the image. Report the PR URL, the version, the dry-run's note about tags, and the exact dispatch the owner must run. Do not dispatch it.
7. **Reinstall from what was published.** After the owner confirms, install the tag and prove the build:
   ```bash
   dkify upgrade --path <clean checkout of the tag>
   dkify --version
   dkify doctor
   ```
   `dkify --version` names the version and the commit. A version alone is not proof.

## Rules

- One release, one PR, one version. Never reuse or move a version backwards; a mistake is the next patch.
- The changelog is written by the bump script from the curated notes. If it is wrong, fix `## Unreleased` before the bump, not the new section after it.
- Never push a tag, create a GitHub Release, dispatch `publish-dkify` or edit the standalone tree. Those are the owner's, and a token that bypasses branch protection is not an agent's to use.
- Never call a release done on a dry-run or a local reinstall alone: the PR, its gates and the published build are the evidence.

## Output

```
dk-release <version>: <part>, PR <url>
Section: <n> curated note(s); generated entries: <n|none (no v* tag)>
Gates: pytest <pass|fail> · dkify check <pass|fail>
Stop: owner dispatch publish-dkify, ref <merge sha>
```

## User input

$ARGUMENTS
