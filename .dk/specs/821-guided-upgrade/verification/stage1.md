# Stage 1 evidence and approval checkpoint

**Date**: 2026-10-21 · **State**: tasks complete; stage closure and core allocation pending owner decision.

## Landed work

| Task | Result | Verified worker commit | Independent review |
|---|---|---|---|
| T001 | Read-only footprint utility, 10 focused controls, allocation evidence | `2b66a4895c2f15d87d9452946590338f4d06ec62` | approve, confidence 0.98 |
| T002 | Actual isolated uv experiment, 14 scenarios, preservation/failure controls | `cb8c369ced8b771dc50d740bdef9b2af9a49cff6` | approve, confidence 0.95 |
| T003 | Plan/run/install schemas, 23 focused contract controls, diagnostic taxonomy | `9015d7d884331a3dc4f1de6329f12b1224ce19cf` | approve, confidence 0.95 |

Tasks were committed only by `task verify` and integrated through swarm merge. The two run IDs were `20261021T071848-598177` and `20261021T072529-f3d5e8`. User drafts were restored after both waves and their bytes match the original pre-flight stash.

## Combined-head verification

- Tested integration head: `f34960aa4f4a0929c5e6da6617edce9cead9ec1f`.
- `dkify --json gates run`: pass; run `20261021T073151-17c4bb`, pytest **3,466 passed in 145.38s**. Local gate log: `.dk/runs/20261021T073151-17c4bb/gates/pytest.log`.
- `uv run pytest -m timing --verbosity=-1`: **46 passed, 3,466 deselected in 56.72s**; run serially after the integration gate.
- `dkify --json check`: pass (config/sync/graph/harness; tags and model skipped for their documented configuration).
- `dkify --json graph check`: clean, including explicit later packaged-schema ownership.
- `dkify report review --md`: three tasks, three attempts, **100% first-pass**, zero escalations, no gate failures.

Later checkpoint edits affect planning/evidence only; no production source or test changed after the tested integration head.

## What is and is not proven

See [allocation](core-allocation.md), [recovery](recovery.md) and [diagnostics](../contracts/diagnostics.md).

Core is exactly 15,350 lines against the 15,350 cap. The four optional extraction candidates total 1,369 gross lines, not proven net savings. The experiment proves synthetic dependency-bearing tool replacement/recovery at declared helper boundaries on the measured macOS/Python/uv platform. It does not prove real dkify recovery, interruption inside uv, concurrency, multi-repository migration or other platforms.

No production updater, new skills, TUI, actual installation/fleet mutation, budget change, push or PR is part of this stage.

## Pending owner decisions

1. Local stage closure: current `build.autoclose=ask` requires an explicit decision; an asynchronous question is pending. No merge is claimed.
2. T004 allocation: retain 15,350 and plan capability-preserving reclaim first, or authorize a hard 17,350 cap for the feature (+2,000 maximum). The latter is a proposed allocation limit, not measured implementation cost. No choice is inferred from silence. Dependency and startup limits remain unchanged under either option.

Record the concrete allocation/reclaim scope and target support boundary in [T004](T004.md), replan open tasks if needed, then resume `$dk-build 821-guided-upgrade`.
