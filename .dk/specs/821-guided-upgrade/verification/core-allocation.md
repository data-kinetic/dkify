# T001 — Core allocation measurement

Measured 2026-10-21 on the stage-1 worktree. This is allocation evidence for T004, not an allocation approval. No runtime module or budget gate was changed.

## Reproduce

```bash
uv run python scripts/upgrade_footprint.py
uv run python scripts/upgrade_footprint.py --json
uv run python scripts/upgrade_footprint.py --reclaim src/dkify/usage.py --reclaim src/dkify/heal.py --reclaim src/dkify/ground.py --reclaim src/dkify/constitution.py
uv run pytest tests/unit/test_upgrade_footprint.py -q
```

The script is a read-only maintainer utility. It does not invoke dkify, import measured code, resolve upstream, install anything or read the machine registry. Its default root is its checkout, independent of the calling directory. JSON includes every Python source's relative path, count and SHA-256 plus a digest of those rows and the budget input. Redirecting stdout to a requested artifact is the caller's decision; the script writes no files.

The counting rule matches `test_core_line_budget`: recursively count every nonblank physical line in `src/dkify/**/*.py`, including comments, docstrings, packaged hooks and synthetic Python fixtures. Moving code under packaged share therefore does not reclaim budget. Test/script code outside that tree is not counted and must not become a hidden production implementation.

## Baseline

| Measurement | Result |
|---|---:|
| Current core nonblank Python lines | 15,350 |
| Existing `CORE_LINES` limit | 15,350 |
| Available allocation | **0** |
| Largest modules | report 982; taskrun 977; usage 939; swarm 900 |

Snapshot SHA-256: `946b0351ba92f7ad024cb17720d5bd8dd9ca3c834ecc00bf4f0d8adccef42867`.

Budget-file SHA-256: `76bdd9245b3b164bfb7134f7aa0aeaa2aefac844be0a4b1081994cbe4b032ac4`.

These identify source contents, rather than a worktree branch or mutable Git ref. A subsequent source change requires a fresh measurement. The script reads the existing literal cap through AST, without importing pytest or running repository code; malformed or ambiguous budget definitions fail rather than guessing.

## Concrete reclaim options for owner review

[Issue #740](https://github.com/data-kinetic/dkify/issues/740) tracks the larger core reduction. The following are measured candidate **gross sizes**, not dead code or proven net savings. Neither removing a capability nor moving it to a connector is authorized by this task.

| Candidate | Gross nonblank lines | Compatibility work required before reclaim |
|---|---:|---|
| `src/dkify/heal.py` | 167 | CLI registration is its direct inbound core reference. Preserve repair verification, attempt refs, exit codes and the heal contract through an optional adapter; preserve dashboard consumption of `heal.json`. Run existing heal and dashboard tests. |
| `src/dkify/ground.py` | 137 | Both `ground` and `model` command surfaces live here. `check.leg_model` calls `ground.findings`; keep model enforcement available and equivalent, rather than treating a missing connector as a passing check. Preserve grounding/model and planning guidance tests. |
| `src/dkify/constitution.py` | 126 | Dashboard calls `constitution.build(scores=True)`. Keep inherited constitution resolution, score semantics and dashboard behavior; machine constitution seeding in scaffold is a separate responsibility. Preserve constitution and dashboard tests. |
| `src/dkify/usage.py` | 939 | `taskrun` calls `usage.after_attempt`; maintainer `scripts/ground_cost.py` imports usage readers. Preserve task-attempt usage events, unknown/null semantics, export contracts, optional integration behavior and existing usage/capture/seam/schema tests. Dashboard consumes usage events, not the transcript reader directly. |
| **Combined candidates** | **1,369** | Gross core would become 13,981 if every candidate vanished with no replacement. Adapter, API seam and compatibility code reduce actual savings. |

Evidence for seams: `src/dkify/cli.py::COMMAND_MODULES`, `taskrun.py`, `check.py::leg_model`, `report.py::_status` and `scripts/ground_cost.py`. No claim that these modules are unused is made. Merely deleting comments, compressing statements or relocating Python into shipped data is not a valid reclaim strategy.

## Allocation choices

1. **Keep the cap, reclaim first.** Owner selects a capability-preserving extraction scope above (or a separately evidenced alternative). Implement it as explicit planned work, retain consumer contracts and measure its *net* reclaimed lines after the full gates pass. Allocate no more than that measured headroom to upgrade modules and their changes to existing modules. Starting with heal offers a small direct seam but only 167 gross lines; it does not establish that the complete updater fits.
2. **Keep the cap, reduce upgrade scope.** Authorize a smaller discovery-only delivery after measuring the corresponding implementation and reclaim. It cannot acquire production lines while measured headroom remains zero. Maintainer experiments and data contracts remain research artifacts, not a fallback updater shipped outside core.
3. **Owner grants an exact revised limit.** T004 must record the numeric cap, upgrade allocation, retained reserve and recovery support boundary. This task supplies no measured implementation size from which to choose that number; no increase is recommended as an unverified estimate.

`--planned-lines N` and repeatable `--reclaim PATH` show arithmetic for a hypothetical allocation without modifying either sources or the cap. Duplicate candidates are counted once, unmeasured paths are rejected, and projections remain labeled `hypothetical-not-approved`. The process exit status reflects the current measured budget, not approval or feasibility of a hypothetical projection.

## Gate for production tasks

**T004 remains required.** Before T005 or later production additions, record an owner-approved reclaim/allocation scope and the measured recovery support decision from T002. The complete feature needs discovery (FR-001), durable recovery (FR-004), migrations, doctor seams and terminal presentation; fitting only the command registration does not establish that the rest fits. Reserve core space for integration changes as well as the new modules. No automatic install or same-version provenance behavior is proven by this measurement utility.

## Verification

The dedicated tests check consistency against the actual gate's counting rule, deterministic fingerprints, byte/mtime nonmutation, inclusion of packaged Python, duplicate candidate handling, malformed caps, invalid projections, external-source symlink refusal and over-budget reporting. Actual source files are never imported by the utility.

Focused result: **10 passed** with `uv run pytest tests/unit/test_upgrade_footprint.py -q`. Task verification supplies the configured integration evidence in the task attempt record; it is not replaced by this focused result.
