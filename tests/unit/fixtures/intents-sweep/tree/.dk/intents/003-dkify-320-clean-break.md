---
id: "003"
title: "dkify carries only the commands the hub and the factory call"
kind: "feature"
status: "draft"
owner: "Operator / Example"
created: "2026-11-02"
updated: "2026-11-02"
version: "1.0.0"
appetite: "two stages"
features: ["003-dkify-320-clean-break"]
---

# Intent: the 3.20 clean break — the self-upgrade engine and the marketplace group leave, the rest stays proven

Reserved as `003-dkify-320-clean-break` in `_attic/roadmap.md` (Phase 1, "the tool that runs the rest"), serving plan
005 (trim). `002-platform-baseline` landed dkify 3.20.1 at `packages/py/dkify`; 3.20.1's own CHANGELOG says the series
"removes what the hub no longer needs … and adds `dkify intent`. Nothing is removed in this version." This is that
removal.

## Outcome

When this is done dkify has no self-upgrade engine and no marketplace command group: upgrading is a reinstall from the
hub tree or a tag, and every command left is one a station, a skill or a person actually calls. The 2,982-line
plan/apply/resume/rollback path and its eighteen proof files are gone, the `dk-upgrade` skill teaches the new verb, and
`dkify --version` still starts in under 60 ms. Operator notices because the pin he reviews is a smaller tree, and because
`dkify upgrade --help` no longer offers him a transaction he has never needed in the hub.

## Users and situation

When a station in the factory (008) or a beta user on the split install (012) needs dkify to move to another build,
they want one command that reinstalls it from a path or a tag, so they can trust the pin without reading an upgrade
engine that exists to migrate installations the hub does not have. When an agent hits the `dk-upgrade` skill, it wants
the verb that still exists.

## Current state (verified)

- dkify is 3.20.1 at `packages/py/dkify` (`pyproject.toml:3`), imported by `git subtree`; a warm `uv run --offline
  dkify --version` takes 0.03 s (5 runs after the first; `[gates]` target is < 60 ms).
- The self-upgrade path: `upgrade.py` 2,151 lines, `upgrade_bootstrap.py` 696, `upgrade_ui.py` 135 (2,982, `wc -l`).
  The verb is registered at `upgrade.py:996` with `--check`, `--plan`, the apply-family modes (`:1001`), `--yes`,
  `--ref`, `--project`, `--all`.
- 21 test files name this machinery (`ls tests/unit tests/acceptance | grep -Ei 'upgrade|market|gitsrc'`): 13
  `test_upgrade*` units, `test_gitsrc` (203 lines), `test_marketplace_leak`, and six acceptance files —
  `test_upgrade_cli` 647, `test_upgrade_recovery` 655, `test_upgrade_end_to_end` 504, `test_upgrade_fleet` 250,
  `test_upgrade_tui`, `test_public_install`.
- The marketplace path: `marketplace.py` 560 lines, `dkify marketplace new|validate|build|publish`
  (`marketplace.py:537-548`).
- **The retired line count is not the "≈ 4k" the roadmap row implies.** `gitsrc.py` (837) is imported by `gates.py`
  (`LOCATING_ENV`), `leak.py`, `render.py`, `stage.py`, `install.py` and `marketplace.py`; `install.py` (392) is the
  entry transaction behind `plugin add|remove|update|list|exec` (`plugin.py:92`), `harness add|update|eject|list`
  (`harness.py:441,474`) and `taskrun.py:706`. Neither is marketplace-only, so neither goes with `marketplace`.
  `upgrade.py` also owns `share_digest` and `legacy_share_receipt`, which `scaffold.py:133,158` needs for `setup` and
  `sync` share publication.
- `packages/py/dkify/.github/workflows/` holds `ci.yml`, `image.yml`, `release-image.yml`, `runner-heartbeat.yml`,
  `tag-version.yml`; `containers/dkify/` (Dockerfile, builder.toml, pins) backs the first two. `image.yml` is a
  pull-request check that builds twice and pushes nothing; `release-image.yml` publishes on a `v*` tag.
- The `dk-upgrade` skill exists in three renderings (`.claude/skills/`, `.agents/skills/`, and the hub `AGENTS.md`
  line) and instructs agents to use `dkify upgrade --plan/--apply/--resume/--rollback`.
- Green: the hub's `[gates]` (`.dk/config.toml`) run `lint`, `typecheck`, `test`, `pytest apps/factory/tests
  tests/conformance` and `dkify check` — they do **not** run dkify's own suite, which runs in
  `packages/py/dkify/.github/workflows/ci.yml` on 3.12/3.13/3.14 plus a non-blocking 3.15 canary.
- Plan status: § Target hub layout still ships "the digest-pinned `ghcr.io/data-kinetic/dkify` image with provenance
  and SBOM — as now"; § What CI costs today says `runner-heartbeat` "moves to the runner's own health endpoint".

## Workstreams

### W1. `dkify upgrade` becomes a reinstall; the reviewed-upgrade engine goes (P1)

- **Problem:** 2,982 lines of plan/apply/resume/rollback, receipts, a self-retaining bootstrap helper and a TUI exist
  to move one installation to another build. In the hub dkify is a pinned subtree copy and a machine installs it from a
  path or a tag, so the engine's whole job is `uv tool install`. Sixteen test files keep proving a path the hub does
  not run, and the `dk-upgrade` skill points agents at it.
- **Do:** replace the verb with `dkify upgrade` = reinstall from the hub tree or a tag (`uv tool install` from a path
  or `git+…@vX.Y.Z`), keeping `--check` as the non-mutating "installed identity differs from the pinned target"
  comparison and printing the command it would run without running it; move `share_digest` and
  `legacy_share_receipt` into the share-publication code `scaffold.py` already owns, with `dk.share.v1` receipts
  byte-identical; delete `upgrade.py`, `upgrade_bootstrap.py`, `upgrade_ui.py` and the tests that proved the old path
  (the 13 `test_upgrade*` units and `test_upgrade_cli`, `_recovery`, `_end_to_end`, `_fleet`, `_tui`), keeping only
  what the new verb and `--check` assert; rewrite the `dk-upgrade` skill and the hub's `AGENTS.md` line to the new
  verb; remove `runner-heartbeat.yml` (plan: the heartbeat moves to the runner's own health endpoint).
- **Don't:** touch `gitsrc.py` or `install.py` — `gates`, `leak`, `render`, `stage`, `plugin`, `harness` and `taskrun`
  import them; delete `install.sh` (`uv tool install` is what it will call); add a compatibility shim or a
  `upgrade` stub that errors; change `requires.dkify` or the `dk.marketplace.v1` lock format.
- **Done when:** `dkify upgrade --help` offers reinstall-from-path-or-tag and `--check` only; on a clean machine
  `uv tool install <hub tree>` → `dkify --version` → `dkify setup` succeeds, and the same from a `git+…@vX.Y.Z` ref;
  `git grep -l "upgrade_bootstrap\|operation_review\|build_plan" packages/py/dkify` is empty;
  `packages/py/dkify/.github/workflows/runner-heartbeat.yml` is gone; `dkify --version` starts in < 60 ms; dkify's
  CI green on 3.12–3.14 and every removal has a CHANGELOG line.
- **Risk:** medium: the upgrade engine is the only path a beta user's install has today, and a bad `install.sh`
  rewrite strands a machine where the old engine would have recovered it.

### W2. The marketplace group goes; `watch` and `report dashboard` survive only on a named reader (P2)

- **Problem:** `dkify marketplace new|validate|build|publish` (560 lines) maintains a marketplace-repo format, while
  plugins and harnesses now live in the hub's `plugins/` and `harnesses/` and the factory's stations call dkify, never
  a marketplace. `watch` (409 lines) and `report dashboard` have no reader named anywhere in the hub today.
- **Do:** delete `marketplace.py` and its tests, keeping the `dk.marketplace.v1` schema in `schemas/` with a note that
  it is a lock format with no producer left; keep `watch` and `report dashboard` with a test, or park both in
  `common/parked-items.md` with their return trigger (dkify Desktop's briefing, 016; the attention harness, 015).
- **Don't:** bump or drop `dk.marketplace.v1` while a lock in the wild records it; remove `plugin` or `harness`;
  leave a deprecated alias behind.
- **Done when:** `dkify marketplace --help` fails with argparse's "invalid choice" (gone, not deprecated);
  `dk.marketplace.v1` still validates a 3.20 lock; `dkify watch --help` and `dkify report dashboard --help` either work
  with a test or are absent and named in the parked register; every remaining command has a test; CHANGELOG names the
  removal.
- **Risk:** low: nothing in the hub calls either verb, and the schema outlives them.

## Constraints

- dkify changes follow `packages/py/dkify/AGENTS.md`: stdlib plus lazy PyYAML, startup under 60 ms, `register(sub)`
  with lazy imports, `emit`, named exit codes, a test for every behaviour.
- `requires.dkify: ">=3.x,<4"` plugin and harness manifests stay valid (3.20.1's stated promise); the removals land
  inside the 3.20 line, each in the CHANGELOG.
- Green is the hub's `[gates]` in `.dk/config.toml` locally and the replay job in CI; dkify's own suite is its
  `ci.yml` on 3.12–3.14, and both must pass before a stage closes.
- Nothing secret is committed; provider keys live only in Doppler and LiteLLM's env; model calls go through LiteLLM
  on Compute-node.
- Actions and images pinned (PINACT, PINIMG); append-only records stay append-only (IMMUT).
- dkify changes are made at `packages/py/dkify` and reach `data-kinetic/dkify` only through the subtree at the split
  (012). The plan and the spec bind; where this intent disagrees, the spec wins and this file is corrected.

## Out of scope

- `dkify intent` (004), the replay cache and `swarm` push behaviour (005), the hub publish job and `verdict-<sha>`
  (006), the alchemy promotion (007), the factory's stations (008, 009), the public split and the catalog (011, 012).
- `gitsrc.py`, `install.py` and the plugin/harness entry transaction beyond their imports of the retired modules.
- The readers that would keep `watch`/`report dashboard`: naming them is in scope, building them is not.
- The dkify container image and `image.yml`, unless Open question 1 is answered the other way (see below).
- Everything in `common/parked-items.md`.

## Known answers

- Which lines leave → `upgrade.py`, `upgrade_bootstrap.py`, `upgrade_ui.py` (2,982) and `marketplace.py` (560).
  `gitsrc.py` (837) and `install.py` (392) stay: `gates`, `leak`, `render`, `stage`, `plugin`, `harness` and `taskrun`
  import them. The roadmap's "≈ 4k" counts those two; this intent corrects the assignment.
- Where `share_digest` goes → into the share-publication code in `scaffold.py`, its only caller, with the `dk.share.v1`
  receipt format unchanged.
- What `dkify upgrade` means now → "reinstall from the hub tree or a tag". `--check` stays because a person comparing
  an installed build with the pin should not have to run an install to find out.
- Does `install.sh` go → no. It calls `uv tool install` and `dkify setup`.
- Where plugin and harness entries come from once `marketplace` is gone → the hub's `plugins/` and `harnesses/`
  (plan 006, intent 014), resolved by `gitsrc` and `install` exactly as today.
- Do the skill and `AGENTS.md` change here → yes, in W1: the skill is the only path an agent has to the verb now that
  the verb is replaced.
- Does the version bump → the removals land inside 3.20, each its own CHANGELOG entry, per 3.20.1's own text.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Accept that a user's installation can no longer self-upgrade in place — it reinstalls instead | Operator | W1, before the merge |
| Keep `watch` and `report dashboard` with a test, or park both | Operator | W2 done-when |
| Whether the dkify container image and `image.yml` leave with `release-image.yml`, or wait for the hub's publish job | Operator | Open question 1; W1 |

## Verification

- End to end: on a clean machine, `uv tool install <hub tree path>`, then `dkify --version`, `dkify setup`,
  `dkify check` in the hub; repeat from a `git+…@vX.Y.Z` ref. `dkify marketplace --help` is gone;
  `dkify upgrade --help` shows no apply/resume/rollback; `dkify --version` under 60 ms; dkify's CI green on 3.12–3.14;
  every removal has a CHANGELOG line; `git grep` finds no reference to the deleted modules or the old verb flags.
  The `replay` job on the stage's PR is the same verdict as the recorded local attempt. Operator signs off on the
  `watch`/`dashboard` decision and on the image question; everything else is machine-checked.

## Open questions

1. Do `containers/dkify`, `image.yml` and `release-image.yml` leave now, or after the hub's publish job builds the
   image? Matters because the plan's layout table still ships "the digest-pinned `ghcr.io/data-kinetic/dkify` image …
   as now", while the roadmap row removes the container and the release workflow claiming the hub builds it — and
   removing `containers/dkify` now also removes the pull-request image check. Default: keep them; 006 takes the image
   over when its publish job builds dkify, so the public tool is never without one.
2. Does the `marketplace` removal wait for `plugins/` to be usable (014), or land now? Matters because a beta user
   installing a plugin by source is the one behaviour that must not regress. Default: land now — `plugin add`
   installs from a git source through `gitsrc`/`install` and does not use the `marketplace` verb.
3. Does `--check` compare against the ref the installation was made from, or against `main`? Matters because the hub's
   CI pin and a beta user's `DKIFY_REF` are different targets, and a check that reports drift against the wrong one
   teaches people to ignore it. Default: the ref recorded at install time; `--ref` overrides it.
