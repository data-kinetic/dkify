# Shared release contract digests

Carbon maintains the canonical release manifest in `release/baseline.candidate.json`.
It pins both repositories' source revisions and independent package versions, both
image digests, and five dkify contracts:

| Manifest key | Exact schema version |
|---|---|
| `run_sync` | `dk.run.sync.v1` |
| `task_sequence` | `dk.task-sequence.v1` |
| `execution_request` | `dk.execution.v1` |
| `execution_event` | `dk.execution.event.v1` |
| `execution_result` | `dk.execution.result.v1` |

Each schema digest is `sha256:` plus the lowercase SHA-256 of its UTF-8 RFC8785/JCS
canonical JSON. Compute it with `dkify.run_sync.content_hash` on the parsed schema
from `schemas/`. Carbon uses the same convention, so formatting and object key
order do not change the shared digest.

`dkify fleet baseline` accepts only a certified manifest with all five exact schema
versions and nonzero digests, compatible contracts, immutable source/image metadata,
and passing evidence for all mandatory acceptance scenarios. Candidate manifests
remain unconfirmed. Manifest validation alone does not establish a deployment or
live provider verification.

## Stable updates and repository proposals

Global updates additionally require a valid stable dkify package version.
Prerelease and development versions are rejected even when the manifest is
certified; stable postreleases remain supported.

Use `dkify upgrades scan /path/to/repository --manifest accepted.json --json`
from the accepted installation to bind a repository proposal to that release.
The command verifies installed version, commit, and clean provenance before
reading repository drift, and refuses custom `DK_TEMPLATES_DIR` overrides.
A mismatch reports an error and produces no proposals: run the command with the
accepted installed interpreter instead. HTTPS manifest locations require a
network read; neither local nor remote binding installs anything or modifies
repositories.

Without `--manifest`, proposals compare the current installation's templates and
are explicitly labelled `unaccepted-current-installation`. JSON includes the
actual source identity and, when bound, the accepted baseline identity. Including
installed packs remains the default; application is a separate explicit upgrade.

## Cutting a release: test, then tag

Every dkify tag, prerelease or stable, is cut from a commit `release.yml` has already
passed. `v3.0.0rc1` and `v3.0.0rc2` were tagged first and tested after; both runs failed
against the installed wheel, and because a published tag is never moved, each failure
cost a version number.

1. **Merge** the release PR to `main`, with `pyproject.toml` already declaring the version.
   PR CI runs the full suite against the exact non-editable wheel (the `wheel` jobs in
   `ci.yml`), so install-mode failures surface here, not after a tag.
2. **Run the release workflow on `main`, without a tag:**
   `gh workflow run release.yml --ref main`. It builds the wheel and source archive once,
   runs the suite against that exact installed wheel in six shards, and runs the pinned
   Goose render and the offline standalone acceptance on the same wheel (see "How the
   release run is laid out" below). A dispatch on `main` publishes nothing, because the `pilot`
   job runs only for a tag ref. Always dispatch on `main`. A dispatch on a tag ref
   (`--ref v<version>rc<n>`) is not a test run: the tested-first check applies only to
   tag pushes, so it is skipped, and for an `rc` tag the `pilot` job publishes the
   prerelease from the artifacts that same run tested.
3. **Wait for it to pass**, and note its commit: `gh run list --workflow release.yml
   --event workflow_dispatch --limit 1 --json headSha,conclusion`.
4. **Tag that exact SHA** and push the tag:
   `git tag v<version> <sha> && git push origin v<version>`. Do not tag a later `main`.
   GitHub refuses the push unless that commit already carries a passing `package` check
   (see "Enforcement" below).
5. The tag push reruns `release.yml`. Before building anything it checks that the tag
   matches `pyproject.toml` and that a successful `workflow_dispatch` run of `release.yml`
   exists for the same SHA; either missing refuses the tag. An `rc` tag then publishes a
   GitHub prerelease from the artifacts it tested.

### How the release run is laid out

`release.yml` builds once and tests those exact bytes in parallel:

```
build ──┬── test · 1/6 … test · 6/6 ──┬── package ── pilot (rc tags only)
        └── gates ────────────────────┘
```

| Job | What it does |
|---|---|
| `build` | Checks the tag matches `pyproject.toml` and, on a tag push, that a dispatched run already passed the SHA. Then `scripts/build-release.py` builds the wheel, sdist, `commands-digest.txt`, candidate `release.json` and `SHA256SUMS`, uploaded as the `dkify-candidate-<sha>` artifact, and publishes the sha256 of that `SHA256SUMS` as its `candidate_sums` output. Nothing else in the run builds anything. |
| `test · N/6` | Six jobs. Each downloads the candidate, checks the pinned digest and then `SHA256SUMS`, installs the exact wheel non-editable into a fresh venv, and runs `--shard=N/6` of the suite under `env -u PYTHONPATH` with `-n auto --dist worksteal`. The shards are the same duration-balanced split `ci.yml`'s `wheel` jobs use (`tests/conftest.py`). |
| `gates` | Checks the pinned digest and `SHA256SUMS`, installs the same candidate, and runs the pinned Goose 1.50.0 render (`DKIFY_REQUIRE_GOOSE_RENDER=1`) and the offline standalone acceptance, uploading `standalone-acceptance.json`. |
| `package` | The required check. It always runs, and fails unless `build`, every shard and `gates` concluded `success`: a skipped or cancelled job fails it. It then checks the pinned digest and `SHA256SUMS`, adds the acceptance record, rewrites `SHA256SUMS` over everything, publishes that file's sha256 as its `package_sums` output, and uploads `dkify-package-<sha>`. |
| `pilot` | For an `rc` tag only, after `package`: checks `package_sums` and `SHA256SUMS`, then publishes `dkify-package-<sha>`. |

A run takes about 15 minutes: roughly 2 to build, 10 to 12 for the slowest shard (the
shards and `gates` run side by side), and a minute to seal. The single-job suite it
replaced took about 65 minutes on this repository's 2-core runners. The run has ten
jobs in four stages. `build` runs alone; then seven run at once (the six shards and
`gates`); then `package`; then `pilot`, which is skipped unless the ref is an `rc` tag.
The stage of seven can queue behind PR CI when the account's concurrent-job limit is
reached.

**Timeouts.** Every job has one: 20 minutes for `build`, 30 for each shard and for
`gates`, 10 for `package` and `pilot`. A hung test (a server that ignores SIGTERM, say)
fails its shard in 30 minutes instead of holding the run for GitHub's 6-hour default. A
shard that times out has failed; rerun it as below.

**Pinned digest.** An artifact name alone does not identify bytes: a later upload under
the same name would pass a plain `sha256sum --check`, because it carries its own
consistent `SHA256SUMS`. So `build` publishes the digest of its `SHA256SUMS` as a job
output, and every job that downloads the candidate refuses it unless that file matches
the digest before it checks anything else. `package` does the same for the sealed
artifact, and `pilot` checks it before publishing.

**Rerunning a failed shard.** Use "Re-run failed jobs" on the same run and nothing else.
It reruns only the failed jobs and `package`, against the candidate `build` already
uploaded in that run, so every shard has still tested the same bytes. Never rebuild to
get a shard green: do not re-run `build`, "Re-run all jobs", or dispatch a new run and
combine its results with the old one. A new dispatch is a new candidate, and it must pass
every shard on its own.

**Never move a published tag.** If a tag's run fails, fix forward on `main`, declare the
next version, and repeat from step 1. Consumers and caches may already hold the first
tag's artifacts, and a tag that names two commits over its life cannot be pinned.

### Enforcement

**First line: the repository ruleset.** Ruleset `24096332`, "release tags: immutable,
tested before tagging", is active on `refs/tags/v*`. Its four rules:

| Rule | Effect on a `v*` tag |
|---|---|
| `required_status_checks` (context `package`, enforced on create) | The tag cannot be created unless the `package` check has passed on the commit it names. That check is the `package` job of `release.yml`, which passes only if the build, all six shards and the gates passed, so in practice it comes from the dispatched run in step 2. |
| `update` | A published tag cannot be pointed at a different commit. |
| `non_fast_forward` | A published tag cannot be force-pushed to another commit. |
| `deletion` | A published tag cannot be deleted, so it cannot be moved by deleting and re-creating it either. |

The ruleset is a repository setting, not a file in this tree. Change it in the GitHub
settings; nothing in CI modifies it.

**Second line: the `release.yml` gate.** The step "Tag must name a commit a dispatched
release run already passed" repeats the check from inside the workflow, and is stricter
in one way: it accepts only a successful `workflow_dispatch` run of `release.yml`, not
just any passing `package` check. It also still refuses a tag if the ruleset is ever
disabled, loosened or bypassed.
