---
id: "006"
title: "A merge to main publishes a verdict that resolves"
kind: "feature"
status: "draft"
owner: "Nick King / Data Kinetic"
created: "2026-11-03"
updated: "2026-11-02"
version: "1.1.0"
appetite: "two stages"
features: ["007-publish-verdict"]
repository: "https://github.com/data-kinetic/dk.git"
---
# Intent: a green `main` commit publishes what it is and what it can run
This is `006-publish-verdict` from `_attic/roadmap.md` (Phase 2, plan 003), the row that follows the replay work.
## Outcome
Every green `main` commit publishes `verdict-<sha>`: the result, the mode, the runs, the tree, the `checkset` hash and the
image digests of what it produces — a record a cluster can act on without reading the repo. `os-api`'s image is in GHCR by
digest, `gh run download -n verdict-<sha>` validates against `dkav3.verdict.v1`, and every digest it names resolves. The hub
also carries its own `dkav3.app.v1` (v1.1.0) so a tenant's `app.toml` and the hub's agree.
## Users and situation
When a stage merges, Nick (and alchemy's updater, with no one watching) wants one artifact that says what is deployable and
where to get it, so promotion is a lookup rather than a rebuild — and so a later intent can move staging on evidence instead
of on a branch name.
## Current state (verified)
- At `origin/main` `698e0b1` the hub has one workflow, `.github/workflows/ci.yml`; no step publishes an image or a verdict.
  On this branch `publish.yml`, the Dockerfile and the schemas exist (T001–T008), and the 2026-11-02 review found their
  subject, wire shape and pin wrong; the repair is T010–T019.
- The reader is `dkav3.ci.verdict` at `dk-alchemy-v3@0570932`; its `FIELDS` are the sixteen the hub must emit, and it
  refuses `stage` and any unknown key (`src/dkav3/ci/verdict.py`).
- `dkav3.app.v1`: dkify vendors v1.1.0 (byte-identical to the released asset, `2c9be4e5…`), and the hub's pin must be the
  released `platform.json` (`d48efdaa…`) — the earlier `35685fed…` was a fixture's planted bytes.
- `dkify ci checkset` exists on `main` and prints the five-input hash the verdict carries (`packages/py/dkify/src/dkify/checkset.py`).
- The `proof` jobs run in the merge queue and nightly, never per push (`.github/workflows/ci.yml`).
## Workstreams
### W1. Publish the image and the verdict (P1)
- **Problem:** a merged commit produces no artifact anything can act on: no image digest, no record of which gates ran.
- **Do:** `publish.yml` triggered by the completed `ci` **push** run for the default branch — the landed subject — which
  verifies the merge queue's proof receipt for the same tree and checkset, builds `os-api`'s image, pushes it to GHCR and
  records its digest, then writes `verdict-<sha>` in the reader's `dkav3.verdict.v1` profile as an Actions artifact; a
  validator that reads the artifact back with `gh run download`, resolves every digest and lets the pinned reader accept
  it. Corrected on 2026-11-02: a push run carries no `proof` job, and the reader refuses a queue producer.
- **Don't:** publish on any event other than a green `main` push; tag an image by branch or `latest`; let a verdict exist for a
  commit whose gates did not pass.
- **Done when:** `gh run download -n verdict-<sha>` returns a document that validates against the schema and whose image
  digests resolve from the registry (`skopeo inspect` or `docker manifest inspect` in the test).
- **Risk:** a verdict that names an image the registry has not finished accepting — the digest check is the point, and it runs
  before the artifact is written.
### W2. The app contract both sides read (P2)
- **Problem:** `dkav3.app.v1` is 1.0.0 in dkify and 1.1.0 in alchemy, so an app's `app.toml` means two things.
- **Do:** land v1.1.0 in `schemas/` and in dkify's packaged copy, with `.dk/app.toml` for the hub itself, and a test that the two
  copies match (the pattern `dk.intent.v1` already uses).
- **Don't:** keep two versions served at once — the spec says v1.1.0 wins, and nothing consumes 1.0.0 yet.
- **Done when:** `dkify app check` validates the hub's `.dk/app.toml` against v1.1.0, and the packaged copy equals `schemas/`.
- **Risk:** a tenant already on 1.0.0 — none does yet, which is why now is the cheap moment.
## Out of scope
Moving `shared-staging` (that is `007`, in dk-alchemy-v3); the factory (008–010); the catalog and the public split (011, 012).
## Known answers
- The verdict's shape is `dkav3.verdict.v1`, and it carries the `checkset` hash (`_attic/reference/dk Platform — …md`).
- `dev`/`stage`/`prd` overlays stay alchemy's; the hub publishes facts, never cluster state (`common/spec/technical-specification.md`).
## Decisions only a person makes
Production promotion stays a person's, in `007`; membership of the `os-api` image in GHCR is a publish decision nobody needs
to approve once the workflow exists.
## Open questions
1. Does `publish` run for every green `main` commit, or only for commits that close a stage? Default: every green `main`
   commit, with the verdict naming the stage when one closed — a coarse filter loses the evidence for a hotfix.
2. Is the first published workload `os-api` alone, or `os-api` plus a placeholder factory image? Default: `os-api` alone; the
   factory's image belongs to `008`, where it first exists.
3. Where does the hub's own `.dk/app.toml` live: the hub root or `apps/os-api/`? Default: the hub root — one app, one file, as
   a tenant repo has.
## Held conditions
Recorded 2026-11-02; each has a release signal, and none is assumed by the implementation.

| Held | Why | Releases when |
|---|---|---|
| ~~Merge queue on `main` + required check + the merge method~~ | **released 2026-11-03**: ruleset `26428109` is active on `main` — required check `replay (lint, typecheck, test, dkify check)`, merge queue with the **merge commit** method; `replay` runs on `merge_group` too, and the proof gate lives in the publisher (`D-20261103-queue-gates-on-replay-verdict-gates-on-proof`) | a `merge_group` run and the first landed verdict (T009) |
| The first staging profile: `DK_HOSTED_EXECUTION=unavailable` | readiness requires `DK_RUNNER_URL`; shipping a Runner is a provision, not a config | T013 lands the profile and intent `007` adopts it at enrollment |
| The production pin move | a person's approval, never a machine's | a clean 24-hour soak on the exact infrastructure commit and a reviewed rollback |
| The first real verdict (T009) | it cannot exist before this branch lands and a later merge completes the queue | the producer run id, artifact, digest, reader acceptance and refusal controls exist in `verification/T009.md` |

## Verification
`gh run download <producer run id> -n verdict-<sha>` returns the reader's profile and the pinned reader accepts it by
producer run id; every digest resolves; `dkify app check` passes on the hub's `.dk/app.toml` with the pin verified from
`.dk/platform/`; the packaged and canonical `dkav3.app.v1` are byte-identical to the released asset.
