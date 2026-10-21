---
id: "001"
title: "Incident verification and doctor CI recognition"
version: "1.0.0"
created: "2026-10-13"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-13-incidents-and-doctor.md"
---

# Incident verification and doctor CI recognition

Owner approved 2026-10-13, as part of DK-OS maintenance.

1. Map the ten recorded incidents to source changes; run regression proofs in isolated homes. Fix remaining reproducible cases without weakening guards or time budgets.
2. Recognize custom GitHub Actions CI that executes `dkify check` rather than requiring the generated workflow filename. Keep disabled, commented, or irrelevant text from counting as coverage.
3. Run focused tests, lint and required suite; record evidence and attribution. Install only a verified checkout and preserve the installed dkify-ops extension.

## Verified result

The full non-timing suite passed: 2,884 passed, one optional real-3.x-checkout test skipped (fixture absent). The isolated timing suite passed 43 tests. Pinned uv/bun workflow checks and `dkify --json check` passed. Tests used a temp DKIFY_HOME; local sockets/process inspection needed execution outside the sandbox. The initial temporary environment lacked pytest console scripts; that environment was repaired before these successful full runs. No test was weakened to hide an environment failure.

Doctor discovers direct, blocking PR check steps in any YAML workflow. It excludes disabled/nonblocking jobs and steps, quoted/comment/heredoc mentions, malformed YAML and manual-only workflows. It describes discovery, not branch protection or shell failure propagation. Tests reproduce DK-OS's custom `ci.yml` false warning and cover negative cases.

| Incident fingerprint | Fixing commit | Proof |
|---|---|---|
| f94a7425777dc609 (#668) | fdb35c00633922fdf0e6a1c9d003f2caf16f7658 | Constitution example validates in the full suite. |
| cd8405743958c59c (#669) | 5a5de40197631902a4497a72fbc07ef3e174a273 | Dirty task-row refusal preserves edits. |
| a4485182892732d0 (#670) | 7e62775c6ebc4ec1fa1a8fe18cead9f58c8b53e9 | Closed-reader tests preserve internal pipe error reporting. |
| 3217c7b5d7fbff0a (#671) | 6bf814df38ef49d088ba7c55b1a15506a299cf19 | Later landed attempts supersede old failures. |
| c4c14f4a4763d096 (#672) | d1b010ac65347bb350c1f8b102e4dd34ae3f8444 | Preflight refuses an uncommitted project marker before stashing; regression red before, green after. |
| 34a85b38040d4bf1 (#673) | e39a6f5e4fcd81ac38e2b69a364507a12b95a466 | Exact seven-file upstream port from d7705aa374572bfb228275a783e180eaaa778152; Python heredoc `Python >=3.11` yields no false write target, with guard and OMP parity regressions retained. |
| ad3ba84a3f8d1c69 (#674) | 6bf814df38ef49d088ba7c55b1a15506a299cf19 | Worker state is consulted; self-referential hook events excluded. |
| 5796619244d41fe0 / d296f52cf8598835 (#667/#679) | 6bf814df38ef49d088ba7c55b1a15506a299cf19 | Controlled active-feature stop own-work p95 16.94 ms, maximum 17.07 ms, 20 warm samples; timing regressions pass. |
| 9c1b7dda33255bfa (#675) | 04bfedd700de7e3c73fa2c1482106df874ff6c6e | Controlled tag own-work p95 1.15 ms, maximum 1.16 ms while the project command took at least 106.41 ms; timing regressions pass. |

Latency measurements are controlled fixture results, not claims about original project workloads. The installed environment was inspected and contained no dkify extensions or dkify-ops package to preserve. Source version remains 3.8.0; no release bump was requested.
