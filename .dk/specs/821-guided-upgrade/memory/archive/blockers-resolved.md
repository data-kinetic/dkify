# Resolved blockers

## T004-B001 — measured core allocation needs the owner (2026-10-21)

**Status**: Active
**Affects**: T004-T020
**Needs**: Nick's exact allocation/reclaim decision in verification/T004.md; no new cap was granted by the build instruction.
**Evidence**: verification/core-allocation.md measures 15,350 lines against the 15,350 cap and 1,369 gross candidate extraction lines, explicitly not net savings. The actual uv mechanism experiment passed 14 synthetic scenarios, with real dkify recovery still gated at T011.
**Choices offered**: Preserve 15,350 and plan capability-preserving reclaim first, or authorize a hard 17,350 cap for this feature (+2,000 maximum). Both leave dependency/startup constraints intact. Neither has been answered.
**Stage checkpoint**: Stage 1's three tasks are green and independently approved; build.autoclose=ask also needs a local-closure decision. The command, migrations, TUI and companion skills are not implemented yet.

**Resolution**: Nick explicitly approved local closure and 17,350 on 2026-10-21; T004 committed the signed ruling and exact cap in 285844a6fba0177091b53c4d291ef9c83cf3455b.

## T022-B001 — Additional core allocation awaiting owner decision (2026-10-21)
**Status**: Active
**Affects**: T022, T012 and downstream remaining implementation
**Needs**: Nick to approve or decline the exact proposed18,350 cap; current17,350 limit remains. Proposal in verification/allocation-extension.md, async question pending. T011 can proceed onlywithinexisting635 headroom. No further budget/dependency/startup exception is implied.
**Update after T011**: T011 verified and integrated; core is 17,219 / 17,350, leaving 131. Twelve tasks landed and zero runnable. The remaining runtime estimate is 525–955 lines. T012 and downstream tasks remain held; the proposed additional 1,000 is unchanged and unapplied.

**Resolution**: Nick replied “continue with $dk-build to complete the work” immediately after the concrete 18,350 (+1,000) approval request. This authorizes that exact proposal; T022 records and applies it through task verification. No broader budget/dependency/real-upgrade/PR authorization is inferred.
