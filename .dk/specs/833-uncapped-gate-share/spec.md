# Feature specification: Uncapped gate share

**Feature**: `833-uncapped-gate-share`   **Branch**: `833-uncapped-gate-share`   **Created**: 2026-10-25
**Input**: Philipp's ruling of 2026-10-25, "Cap it, own PR", on data-kinetic/dkify#870, #846 and #832 (feedback incidents, dkify 3.10.0–3.10.1): a gate that declares no worker count asks the machine-wide gate budget for every slot, so one such gate holds the whole budget for its run and every other verify on the machine waits behind it. On this machine every consumer gate is undeclared (dk-web-v3's lint, typecheck, build and e2e; dk-harnesses' ruff, mypy and pytest; dk-icp-personas' two gates), and on 16 Oct one dk-alchemy-v3 pytest gate held all 7 slots for about 30 minutes while every other lane waited. Separate from #785 (feature 829, PR #906, the nested gate budget), which this feature builds beside. Assessed on origin/main f87126ed (dkify 3.10.1); reproduced in `research/repro-uncapped.log`. No product change (this repository has no `.dk/model/`). Grounding: `.dk/ground/gate-budget.md`.

## User scenarios

### US1 — A gate that declares no worker count never takes every slot (P1)

Several sessions and swarm lanes on one machine run `dkify task verify` at once. Each gate asks the shared budget for slots. A gate whose project gave it no worker count today asks for the whole budget, gets every free slot, and keeps them for its whole run; the next verify waits until it ends, and a verify behind two or three of them waits past its own limits. The operator wants such a gate to get a bounded default share, so parallel verifies keep running side by side.

**Why this priority**: it is the starvation the three issues report, and it hits every project that never set a worker count.

**Independent test**: on a 4-slot budget, start two sessions whose single gate declares no worker count; both must be running at the same time.

**Acceptance scenarios**:

1. **Given** a budget of N slots and a gate that declares no worker count, **When** it runs alone, **Then** it is granted the default share: half of N rounded up, at most 4, at least 1.
2. **Given** a budget of two or more slots and such a gate holding its share, **When** a second gate of any request starts, **Then** it starts at once on the free slots and does not wait.
3. **Given** a gate that declares a worker count, **When** it runs, **Then** it is granted up to that count as today, the whole budget included when it asks for that much.
4. **Given** a budget of one slot, **When** such a gate runs, **Then** it gets that slot and other gates queue as today.
5. **Given** a project on a stack preset, **When** its gates run, **Then** the preset's test gate asks for the same default share and its lint and typecheck gates still ask for one slot.

### US2 — A nested gate stays inside the grant it runs in (P2)

A gate's own tests may run `dkify task verify`, whose gate runs inside the outer gate's grant instead of taking slots (#730; #785 extends it to another budget directory). The default share must not change that: a nested gate takes no slot, and it never runs wider than the grant it is in.

**Why this priority**: the share is decided when a gate takes slots; nested gates take none, and the rule must not double-count or widen them.

**Independent test**: an outer gate that declares the whole 4-slot budget runs a nested gate that declares no worker count; the nested gate must take no slot and be told its default share as its worker count.

**Acceptance scenarios**:

1. **Given** an outer gate holding a grant of G slots and a nested gate that declares no worker count, **When** the nested gate runs, **Then** it takes no slot and runs with the lesser of its default share and G.
2. **Given** a nested gate that declares a worker count, **When** it runs inside a grant, **Then** it runs with the lesser of that count and the grant, as today.

### US3 — The operator can see each gate's request and knows what changed (P2)

A project that relied on an undeclared gate taking the whole budget runs that gate with fewer workers after the upgrade. The operator needs to see what each gate asks for, and the release notes must say what changed and how to keep the old grant.

**Why this priority**: a slower gate with no explanation reads as a regression; the fix is one line of configuration once it is known.

**Independent test**: list the gates of a project with one declared and one undeclared gate; each line names its slot request and the budget size.

**Acceptance scenarios**:

1. **Given** gates with and without a declared worker count, **When** the operator lists the gates, **Then** each gate's line names how many of the budget's slots it asks for (a request above the budget shows the whole budget, all it can be granted), and the machine-readable listing gives every gate's request as a number and the budget's size.
2. **Given** a project upgrading from a version where an undeclared gate took the whole budget, **When** its operator reads the release notes, **Then** they say the new default, which gates it affects, and that declaring a worker count (up to the budget size) restores the old grant.

### Edge cases

- A budget of one slot: the share is that slot; nothing changes.
- `[gates] budget` unset (0): the budget is half the cores, and the share follows from that size.
- A declared worker count above the budget: capped at the budget as today; a declared request is the project's own decision.
- A swarm lane's gates (`[gates] lane`) are copies of the configured gates and carry the same request.
- A command that reads no worker variable (a build, a browser suite with its own worker setting) uses the cores it likes whatever it is granted; its slots only keep other gates out. With the share, two such gates can run at once where today the first one excluded the rest (see Assumptions).

## Requirements

### Functional requirements

- **FR-001**: A gate that declares no worker count MUST ask for the default share of the budget: half the budget's slots rounded up, at most 4, at least 1. *(US1)*
- **FR-002**: The preset's test gate MUST ask for the same default share; the preset's lint and typecheck gates MUST keep asking for one slot. *(US1)*
- **FR-003**: A declared worker count MUST be honoured as today, up to the whole budget. *(US1)*
- **FR-004**: With a budget of two or more slots, a gate that declares no worker count MUST never hold every slot, and a second gate MUST start without waiting while the first holds its share. *(US1)*
- **FR-005**: A gate running inside another gate's grant MUST take no slot and run with at most the lesser of its own request and that grant, whether its request is declared or the default share. *(US2)*
- **FR-006**: Listing the gates MUST show each gate's slot request, at most the budget size, and the budget size; the machine-readable listing MUST give every gate's request as a number and the budget size. *(US3)*
- **FR-007**: The release notes MUST state the new default, the gates it affects (undeclared extra gates on every budget of two or more slots, preset test gates on budgets of 2–6 slots) and how to keep the old grant. *(US3)*
- **FR-008**: The change MUST add no configuration key, no doctor code and no dependency, MUST leave the gate-budget file protocol shared with dkify 3.0 unchanged, and MUST keep `src/dkify` within `CORE_LINES`. *(all)*

### Key entities

- **Gate budget**: the machine's worker slots, `[gates] budget` (half the cores when unset), shared by every dkify gate using the same dk home.
- **Request**: how many slots a gate asks for — its declared worker count, or the default share.
- **Default share**: the request of a gate that declares none: half the budget rounded up, at most 4, at least 1.
- **Grant**: the slots a gate holds while it runs (at least 1, at most its request), told to its command as its worker count.

## Success criteria

- **SC-001**: The reproduction (`research/repro_uncapped.py`) shows the undeclared gate holding 2 of 4 slots and the declared 1-slot gate starting beside it; on f87126ed it holds 4 of 4 and the other gate times out (`research/repro-uncapped.log`).
- **SC-002**: For every budget size from 1 to 16, an undeclared gate's request is at least 1, at most 4, and below the budget size whenever the budget has two or more slots.
- **SC-003**: Two sessions on one machine whose gates declare no worker count both run at once on a 4-slot budget, checked black-box through the CLI; on f87126ed the second waits until the first ends.
- **SC-004**: The existing nested-gate tests (#730) and declared-request tests pass with only their configuration made explicit where they relied on the old default.
- **SC-005**: `src/dkify` stays within `CORE_LINES`, the full configured gate passes, and this repository's own gate fits its timeout at the default share with room for a busy machine (measured).

## Assumptions

- The default share is the preset test gate's share from #734 (`min(4, budget)`) with one change: it is also at most half the budget rounded up. It equals today's preset share on every budget of 7 or more slots (14 cores or more: this Mac, and Nick's 18-core M5 Pro), and it is the smallest change that leaves at least one slot free on every budget of two or more. The knobs stay the existing ones: `[gates] budget` for the machine, `workers` for a gate.
- Slots bound how many gates run at once and tell cooperating runners how many workers to start; they do not bound CPU. A gate whose command reads no worker variable used to run alone by accident of asking for everything; with the share it can run beside another. Such a project should declare the worker count its command really uses; the release notes say so. Lowering machine load beyond this (load-aware grants, #870's suggestion) is not part of this feature.
- #846 and #832 have a second cause this feature does not fix: a swarm lane's worktree has no `.dk/config.local.toml`, so a lane loses the lead's local `[gates] lane`, budget and worker counts. The share bounds what such a lane's undeclared gates take; carrying the lead's local gate settings into lanes is a separate change. #870's data (each lane's gate granted up to 6 slots) is a declared request, which this feature leaves as it is.
- Each `DKIFY_HOME` has its own budget directory, so side-by-side installs with their own homes do not share slots. That is outside this feature.
- Feature 829 (#785, PR #906) is not merged. This feature changes how a gate's request is chosen, not how a grant is taken or reused, so it neither needs 829's code nor changes it; its interaction with 829's ancestor grant is FR-005's rule applied to that grant.

## Clarifications

### Session 2026-10-25

- Q: What is the default share for a gate with no worker count — a fixed slot count, a fraction of the budget, or a `[gates]` key? → A: Half the budget rounded up, at most 4, at least 1; no new key. (source: assumption) — a fixed 4 (today's preset share) still hands every slot to one gate on budgets of 4 or fewer; a plain fraction would raise the preset share on large machines; a key adds a contract when `[gates] budget` and `workers` already steer it.
- Q: Does the preset's test gate change too? → A: Yes, on budgets of 2–6 slots: on 2–4 it took every slot, on 5–6 it asked for 4 and now asks for 3; on 7 or more it keeps 4. (source: assumption) — otherwise the guarantee holds for extra gates only, and small machines keep the starvation.
- Q: How does the share interact with the nested gate budget (#730, 829)? → A: It applies when a gate takes slots. A nested gate takes none and runs with the lesser of its request and the grant, the formula both #730 and 829 already use; this feature has no code dependency on 829 and is based on main. (source: assumption)
- Q: What happens to configurations that relied on an undeclared gate taking the whole budget? → A: The release notes (changelog and upgrade guide) say so and give the one-line fix; `gates list` shows each gate's request. No doctor finding and no warning: an undeclared gate is a valid configuration, and a doctor warning would fail doctor for nearly every project. (source: assumption)
- Q: Can a gate still have the whole budget? → A: Yes, by declaring a worker count at least the budget size, which is capped at the budget as today. (source: assumption)
