# Build execution plan: 821-guided-upgrade

Re-analyzed after Stage 1 tasks on 2026-10-21. Stages 1 and 2 closed locally; T001-T004 landed and independently approved. Nick approved the 17,350 cap and local closure; no further operator decision is pending. Discovery review found three high defects, explicitly assigned to T021 before any downstream preview. No unassigned critical/high findings. Jev is not configured; coverage was checked against all 14 FRs and seven SCs manually. Nick approved local closure and the exact 17,350-line cap; T004 recorded/applied that decision. Packaged schema copies are explicitly declared in T010 for later runtime validation.

## Stage 1 — Setup and feasibility

- Wave 1: T001 mid→premium and T002 premium, parallel in separate worktrees; no shared declared paths. Lead coordinates and reviews rather than implementing during the wave.
- Wave 2: T003 mid→premium, serial after both experiments. Define contracts from observed recovery limits rather than assumed atomicity.
- Judge review: T001 allocation evidence, T002 isolated install/failure behavior and T003 contract/fingerprint boundaries.
- Hotspots: shared uv/global environment variables, private output paths, process teardown, inaccurate recovery claims. Read install.sh, proc.py, scaffold.Transaction/setup and budget gates before work.
- Exit: full configured gates and check; no real runtime/config/registry mutation. Then record the concrete allocation decision required at T004.

## Stage 2 — Owner allocation

- T004 premium; explicit operator gate, never auto-filled. No worker should infer an increase from the build request.
- Review exact cap/reclaim scope and install support evidence. If reclaim changes file ownership, replan only open stages first.

## Stage 3 — Read-only preview

- T005 premium and T006 premium in parallel; T021 premium after T006, T007 premium after all three, then T008 mid→premium serial.
- Judge all five: doctor output compatibility and preview nonmutation are critical-path/hotspot behavior.
- Hotspots: doctor/scaffold/config, registry/worktrees, target provenance, render cache hydration and canonical plan inputs.
- Run the read-only command end to end earliest; no apply mode before Stage 4.

## Stage 4 — Recoverable activation

- T009 premium → T010 premium → T011 premium → T012 premium serial. T009 now explicitly owns upgrade.py provenance producer wiring and existing layer/override compatibility fixtures; T010 owns bootstrap.py durable writer so T011 can reuse it in its stable snapshot.
- Judge all: share freshness, backups, locks, external helper, signal teardown, offline old-runtime reconstruction and stale-plan consent checks.
- Hotspots: paths/scaffold/init receipt fast paths, process groups, mode/byte preservation, recovery journal state transitions.

## Stage 5 — Repository alignment

- T013 premium → T014 premium → T015 mid→premium serial because the coordinator is shared.
- Judge all: preserve edited output/user policy, honor server locks, retain trust/manual outcomes and true legacy refusal.
- Hotspots: config origins, ownership record corruption, per-root active/dirty state and rollback format dependencies.

## Stage 6 — Terminal, skills and integration

- T016 mid→premium serial; T017 mid→premium and T018 mid→premium parallel; T019 mid and T020 premium parallel after skill phase.
- Judge T016, both skills and T020. Check that the UI cannot bypass engine consent and that audit recommendations never mutate source memory by default.
- Hotspots: PTY/resize/fallback/JSON behavior, skill adapters/lint, dependency/startup/core budgets and all-eligible fleet outcome accounting.

## Stop/authorization boundaries

Nick approved local stage closure on green gates/check and the 17,350 core cap on 2026-10-21. No push/PR/merge is enabled. No additional budget increase, new dependency, actual installation or real fleet upgrade is implicitly authorized. T004 records the concrete owner allocation; startup/dependency and real-upgrade consent constraints remain.

## Re-analysis after discovery review

T005 passed and was independently approved. T006 passed its full gate but review requires T021: isolate Git lookup from app configuration, reject external launcher symlinks, and validate staged cache through bytes/detached HEAD without executing cached Git metadata. T007 depends on T021 and now owns diagnostic schema synchronization and producer controls. All 14 FRs/seven SCs remain covered; graph check is required before dispatch. T007 must avoid `git status` for pure dirty checks: a synthetic probe proved clean filters execute despite GIT_OPTIONAL_LOCKS=0; use index/tree records and direct blob hashing instead.

## Re-analysis before activation

Stage3 tasks T005-T008/T021 landed and independently approved. T008 acceptance output was renamed test_upgrade_cli.py after an actual pytest basename collision; future T012 references follow the actual path. T008 startup regression was fixed by lazy metadata import, preserving the original budget test. T009/T010 serialize on upgrade.py, with explicit source receipt wiring, declared compatibility fixtures and shared stable durable-writer ownership. No new requirement, dependency, cap or gate change. All14 FR/sevenSC coverage remains; no unassigned critical/high finding.
