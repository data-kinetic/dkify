# Delivery plan: dkify 3.x plugins and harnesses, agent-orchestrated

Date: 2026-09-27. Status: **approved 2026-09-27** (tracks and a cap of 3 agents; a 4th agent approved for #372). Orchestrator: the `dkify-v3` session (main checkout). Workers: background agents, each in its own git worktree, each producing one PR-sized change.

## Owner rulings this plan encodes (2026-09-27)

1. **Dash IDs everywhere.** Command IDs are `<name>-<verb>` wherever stored or shown. No dotted IDs. Existing dotted pack IDs (`cap.setup`) migrate to dashes through upgrade, with the usual hash guards.
2. **DK-OS v3 supersedes Carbon.** Every Carbon handoff in specs 013, 015 and 016 becomes a *DK-OS handoff, deferred*. DK-OS wiring (#372, run sync, plugin registration) happens after 015 and 016 ship. DK-OS contract facts come from the live `dk-os-v3` session.
3. **Test infrastructure: all four recommendations.** Test then tag; parallel release suite; wheel-mode suite on PRs; hermetic HOME for every test.

## Design consequence of ruling 1 (must be in the amended 015)

`normalize_command` today prefixes `dk-` onto any bare name and rewrites `dk.x` to `dk-x`, so `dataset-onboard` would become `dk-dataset-onboard` (015 analyze A1). With dashes, the namespace **must be resolved against a registry, never by string shape**:

- `dk-*` is core only. `dk` stays a reserved name.
- `<name>-<verb>` resolves to an app harness or plugin only when `<name>` is a registered owner (`app:<name>`, `plugin:<name>`).
- Harness and plugin names may not equal any core verb (`plan`, `specify`, …), so the legacy bare-verb alias `plan` → `dk-plan` stays unambiguous.
- `normalize_command`'s legacy rewrite stays for the `dk` namespace only.

## Tracks

| Track | Work | Agents | Starts when | Merges when |
|---|---|---|---|---|
| **R — release** | PR #474 merge → dispatch `release.yml` on the merge commit → tag `v3.0.0rc3` only if green → reinstall locally | orchestrator only | now | done before T merges |
| **T — test infra** | one PR: parallel release suite (`-n auto`), sharded wheel-mode job on PRs, autouse hermetic `HOME` for all tests (replacing today's point patches), release checklist "test then tag" in `docs/release-baseline.md` | 1 implementer, 1 reviewer | now (worktree off PR #474's branch) | after rc3 is tagged |
| **S — spec amendments** | apply rulings 1–2 to both kits; fix every open analyze finding (015: A1–A5; 016: A1–A9); renumber decisions so 015 takes D028–D033 and 016 follows; re-run `/dk-analyze` to zero HIGH/MEDIUM | 2 in parallel (015, 016), then 1 reviewer | now | one spec-only PR, after rc3 |
| **I1 — implement 015** | `/dk-stage` into PR-sized stages; one implementer agent per stage, in order; the independent ledger track (T019–T022) in parallel with the render track | 1–2 at a time, ~5 stages | S merged | each stage: its own PR, green PR CI **including wheel mode**, independent review |
| **X1 — plugin sources** | author `hubspot` and `google` in `data-kinetic/dkify-marketplace-private` against the frozen `dk.plugin.v1` contract | 1 | 016 stage S1 (plugin manifest contract) merged | its own repo PR |
| **I2 — implement 016** | stages S0–S8 with the corrected dependencies (S5 after S4; S6/S7 parallel with S3–S5); gate T001 = 015's five dependencies on `main` | 1–2 at a time, ~8 stages | I1 complete | per stage, as I1 |
| **D — DK-OS wiring** | `/v1/*` paths plus `X-DKOS-Org` (#372), run sync and plugin registration retargeted, coordinated with `dk-os-v3` | planned later | I2 complete | — |

Releases: `3.1.0rc1` after I1, `3.2.0rc1` after I2, each through the Track T test-then-tag process.

## How I orchestrate

- **One writer per file at a time.** Before dispatching parallel agents I check the dependency graph (`/dk-graph`) for file overlap; overlapping tasks are serialized.
- **Every worker brief is self-contained.** It includes scope, files, acceptance, the frozen-contract list, the dash-ID rule, the attribution rule and "dk- skills only, never superpowers".
- **Every worker must prove its change** before handing back: the full CI-form suite (editable), the wheel-mode suite, and `upgrade --check` purity on the historical fixtures when upgrade behaviour changes. A worker that cannot pass reports blocked; it never lands red work.
- **Independent review** by a separate reviewer agent on every PR; I merge only after review and green CI.
- **Permissions.** Workers need to run `dkify` and `gh` from worktrees; if a denial appears I stop and route it to you, never around it.
- **Cost control.** At most 3 agents run at once. Spec amendments cost roughly the original pipeline runs (about $15 each, as observed). Each implementation stage is one implementer plus one reviewer.
- **Status.** One progress line per merged stage; a dashboard is optional.

## Approval asked

Approve the tracks and the concurrency cap (3 agents at a time). On approval, Track R continues (already authorized), and Tracks T and S start immediately in parallel.
