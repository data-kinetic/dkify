# Resolved blockers: 823-public-readiness

## T006-B001 — Exact scope and contacts await owner decision (2026-10-22)
**Status**: Active
**Affects**: T006 and its dependent tasks
**Needs**: Nick reviews draft PR830 and approves/revises the concrete packet bound in verification/publication-proposal.md, supplies the actual monitored private security route and CODEOWNERS handle/team, and Stage1 is merged/validated before Stage2.
**Boundary**: No authority is inferred from local auto-close or tests. Rights/content and two unexplained delta holds remain protected; later settings, retirement and public conversion need their separate actual approvals.

**Resolution**: Nick's actual continuation instruction and squash830 resolve the preparation-stage hold. T006 records scoped authority and exclusions; missing contact/ownership facts continue under T014-B001 and monitoring prerequisites under T011-B001. They are not claimed resolved.

## T012-B001 — Hatch forced VCS-ignore inclusion (2026-10-22)
**Workaround**: Preserve T012 pending files and diagnostics; implement scoped T034 build-only hook before resuming. Do not allow unexpected payload or weaken poison controls.
**Status**: Active
**Affects**: T012

**Needs**: Real backend root/ancestor Git/Hg poison and no-VCS source-rebuild controls green under T034; then refresh T012 against its verified predecessor. No full task gate was attempted.

**Resolved**: T034 landeddf053f44, native approve0.97, actual32backend builds across1.27.0/1.32.4 with poisoned-root/ancestor and no-VCS rebuild controls; unchanged full gate3989passed/3skipped. This resolves the forced-ignore implementation prerequisite only; T012 full production payload/stamp/install evidence is still required.
