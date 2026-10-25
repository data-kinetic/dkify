# Feature 832-cli-a2a-mailbox — Stage Status (as of 2026-10-25)

**Branch**: 832-cli-a2a-mailbox
**Feature dir**: .dk/specs/832-cli-a2a-mailbox/
**Pipeline state**: init
**Current stage pointer**: Stage 0
**Last updated by**: /dk-stage init at 2026-10-25T11:20Z

## Dashboard

Stage 0 ⏳  Stage 1 ⏳  Stage 2 ⏳

Three planned stages, one PR each: this planning PR, the mailbox, then waiting, the session-brief count and the
guidance. A fourth, an HTTP transport to dk-os `/v1/messages`, is named in plan.md and not planned: it waits for a
reachable dk-os instance. Every stage is `code-only-safe`: an additive command nobody runs until they choose to, and
the release follows #879 K6 (after launch).

## Stage 0 — Specification and plan ⏳

**Entry gate**: the planner brief of 2026-10-25; 832 free on main, on the remote and in every local ref
**Exit gate type**: code-only-safe
**Exit gate**: spec, plan, contracts, stage-status and tasks committed on the local branch; graph check clean; analysis.json with no open critical or high finding; Philipp opens the planning PR and it is merged, which accepts O1 (≈170 core lines) unless Philipp rules O2/O3
**Task range**: none (planning artefacts only; `dkify stage close` needs rows, so the pointer moves to Stage 1 by a Replan history entry once the planning PR merges)
**Delegated via**: planner session (spec, clarify, plan, tasks, graph check, analyze)
**PR**: not opened
**Merge sha**: —

## Stage 1 — The mailbox ⏳

**Entry gate**: Stage 0 merged; Philipp's ruling recorded on verification/T001.md's Signed-off-by line by Philipp, and T001's hold removed by a Replan history entry
**Exit gate type**: code-only-safe
**Exit gate**: T001–T008 landed + full gate green + PR merged; interop with dk-os `a2a.mjs` proven both ways (T008, not skipped); `src/dkify` delta ≤ ≈150 + 20%
**Task range**: T001-T008
**Delegated via**: /dk-implement (T003 and T004 are one wave; /dk-swarm if two lanes are free)
**PR**: not opened
**Merge sha**: —

- ⏸ T001 — Record the ruling on the core-line choice
- ⏳ T002 — Baseline: core lines, `--version`, brief time, the script's last commit, node
- ⏳ T003 — Store tests, red first
- ⏳ T004 — CLI and interop tests, red first
- ⏳ T005 — The store (`src/dkify/a2a.py`)
- ⏳ T006 — The CLI wiring
- ⏳ T007 — CHANGELOG and capability row
- ⏳ T008 — Stage 1 proof

**Deferred from Stage 1** (with explicit reason + natural reschedule):
- ⏸ T001 — operator-sign-off: the merge of the Stage 0 PR (O1) or Philipp's ruling for O2/O3 — natural reschedule: the day the planning PR merges; Philipp signs and removes the hold, then T001 runs first — preconditions doc: verification/T001.md

## Stage 2 — Wait, session brief, guidance ⏳

**Entry gate**: Stage 1 merged
**Exit gate type**: code-only-safe
**Exit gate**: T009–T013 landed + full gate green (and the `timing` tests serially) + PR merged; the brief's wall time within 5 ms of T002's; feature delta ≤ ≈170 + 20%
**Task range**: T009-T013
**Delegated via**: /dk-implement (T010 and T012 are one wave)
**PR**: not opened
**Merge sha**: —

- ⏳ T009 — Wait and brief tests, red first
- ⏳ T010 — `inbox --wait` and `unread()`
- ⏳ T011 — The session-brief line
- ⏳ T012 — Guidance (`docs/a2a.md`), CHANGELOG, capability row
- ⏳ T013 — Stage 2 proof

## New decisions by stage

- Stage 0: D-20261025-a2a-in-core, D-20261025-a2a-script-format, D-20261025-a2a-brief-by-registration

## Replan history

(none)

**Next action**: Philipp opens the Stage 0 planning PR (spec, plan, contracts, tasks) with the core-line choice up front; after it is merged, sign verification/T001.md, remove T001's hold with a Replan entry, and run Stage 1 with /dk-implement.
