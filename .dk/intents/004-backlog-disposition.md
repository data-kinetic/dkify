---
id: "004"
title: "Backlog disposition (2026-10-20)"
version: "1.0.0"
created: "2026-10-20"
updated: "2026-10-21"
status: "imported"
owner: "Nick King"
repository: "data-kinetic/dkify"
legacy_path: ".dk/plans/2026-10-20-backlog-disposition.md"
---

# Backlog disposition (2026-10-20)

Owner request: coordinate the other agents, resolve dependencies and clear the backlog. Audited against main/v3.10.0, commit 3dc362b78a5e8f095b53d2104fb4691c4a22bf78.

## Released fixes closed

Closed 45 issues after checking fixing-commit ancestry and the full non-timing suite on the exact released source. Each issue has a public evidence comment. Matching local feedback entries were already fixed; no historical record was rewritten.

| Issue | Fix | First release |
|---|---|---|
| #760 | `1d0f20c7` | v3.9.0 |
| #761 | `0ec2e228` | v3.9.0 |
| #762 | `0ec2e228` | v3.9.0 |
| #763 | `d654151f` | v3.9.0 |
| #764 | `0ec2e228` | v3.9.0 |
| #765 | `7aef7a2f` | v3.9.0 |
| #766 | `d55d2b85` | v3.9.0 |
| #767 | `7c0fe213` | v3.9.0 |
| #768 | `f19991c6` | v3.9.0 |
| #770 | `b6835a05` | v3.9.0 |
| #771 | `5f445da2` | v3.9.0 |
| #772 | `2d38df91` | v3.9.0 |
| #773 | `bfceb510` | v3.9.0 |
| #774 | `8aaf1f7f` | v3.9.0 |
| #775 | `2d38df91` | v3.9.0 |
| #776 | `5f445da2` | v3.9.0 |
| #777 | `8aaf1f7f` | v3.9.0 |
| #778 | `b6835a05` | v3.9.0 |
| #779 | `8aaf1f7f` | v3.9.0 |
| #781 | `2f83a171` | v3.9.0 |
| #782 | `2f83a171` | v3.9.0 |
| #784 | `2f83a171` | v3.9.0 |
| #786 | `77e1cec4` | v3.9.0 |
| #797 | `8ae290b6` | v3.9.1 |
| #717 | `2d38df91` | v3.9.0 |
| #718 | `2d38df91` | v3.9.0 |
| #719 | `2d38df91` | v3.9.0 |
| #720 | `b6835a05` | v3.9.0 |
| #721 | `7c689641` | v3.9.0 |
| #722 | `7c689641` | v3.9.0 |
| #723 | `9dc9d59c` | v3.9.0 |
| #724 | `2d38df91` | v3.9.0 |
| #725 | `e7091a3d` | v3.9.0 |
| #726 | `f12ae5a5` | v3.9.0 |
| #727 | `b6835a05` | v3.9.0 |
| #729 | `f12ae5a5` | v3.9.0 |
| #730 | `b6835a05` | v3.9.0 |
| #731 | `7c689641` | v3.9.0 |
| #735 | `9dc9d59c` | v3.9.0 |
| #736 | `9dc9d59c` | v3.9.0 |
| #737 | `2d38df91` | v3.9.0 |
| #704 | `7446f0e5` | v3.9.0 |
| #708 | `da1cacec` | v3.9.0 |
| #751 | `9dc9d59c` | v3.9.0 |
| #755 | `9dc9d59c` | v3.9.0 |

## Review queue

| PR | Disposition |
|---|---|
| #812 | New: recover the unmerged #798 feedback-attribution fix on v3.10.0; 3,162 non-timing tests, all 46 serial timing tests, focused contract/privacy/budget checks and dkify check pass. |
| #813 | New: reject malformed sync ownership records before rendering, preserving every file; 14 red-before cases, 127 focused and 3,155 full-suite tests pass, plus dkify check. |
| #810, #811 | CI green; updater provisioning guide and onboarding handoff, retained for owner merge. Installed machine CLI is already 3.10.0. |
| #809 | CI green; rename header/number/record/match improvements remain beyond the basic released rename. Retain, #705 open. |
| #806 | CI green, draft; product-model Tests resolution, overlaps and guidance remain beyond 005. Retain. |
| #802 | CI green; grounding guidance and measured costs remain beyond 005. Retain; conditional benchmark limitations remain explicit. |
| #739 | Partially overlaps released #704; retains batched reads and uncommitted worktree-number discovery. Retain for scoped integration review. |
| #749 | Date-slug IDs shipped, but per-file decision writer/index/legacy lookup did not. Retain for #706. |
| #750 | Baseline #708 shipped; rebase/covering-history and clean-tree proof behavior remain. Retain for review. |
| #702 | Conflicted old branch with additional lexer/OMP and project-marker tests. Reconcile from fresh main; not an empty duplicate. |
| #748 | CI/image green but held publication acceptance and an owner policy decision remain. No release-policy reversal or publication authorized. |

All ten pre-existing open PRs received concrete disposition comments. Their reported successful CI runs are head-run evidence, not a claim that merging now has been verified.

## Coordination and remaining dependencies

- #759 is corrected from the owner handoff and is the interim governing C1 correction until a dedicated spec exists: NOKEY local; VERSN/VERLOG distinct; explicit seed list rather than a false count; six supply-chain/GitOps candidates; narrower scopes/severities; strict TYPED and no-explicit-any; exact content/checkset/build/producer/CI execution/attempt proof with negative fixtures and real-command fallback. No new catalog ID or C1/C2 release is claimed.
- dk-os was asked for the exact census/seed list and NODUP/SEGMN meanings, provenance-negative fixtures and current regressions. Its T030 remains held. The recommendation categories contain 24 IDs plus omitted ARGOPROJ; older ATTRB/SIGOBS/SEGMN entries and existing PLATFORM_PIN need explicit reconciliation rather than inferred adoption.
- dkav3 agent confirms 3.10.0 adopted locally at f5225b57 with setup/sync/check and 4,388 tests green (7 existing tool skips), not yet merged; no current dkify blocker. Its declared task will correct stale tag-catalog contract semantics after the active wave. Platform-v1.0.0 assets are unchanged. Source contract checkpoint: d9deb669ed99c2f166a7478fd44fbb0d32361ca9 on 007-pull-based-apps.
- #714/#728: DK_CHANGED_FILES producer exists in released dkify; external Jev consumer proof is still missing. #732: remote publication lists jev tags through 0.2.2, no advertised 0.2.3. Asked both peers to identify the harness owner or a published corrected consumer pin. Peer checkout inspected read-only.
- App updater stays deferred until owner provisions the App. No intentionally red workflow or continue-on-error workaround is approved.

## Real remaining work

| Group | Issues | Next evidence/action |
|---|---|---|
| New fixes | #798, #799 | Review/integrate #812 and sync ownership-record shape fix; close only after integration. |
| Task/session ownership | #752, #754, #756, #787 | Negative staged/unstaged foreign-edit tests, scoped commit/rollback and swarm ownership guard; independent worktrees meanwhile. |
| Reporting and recovery | #780, #783, #795, #796 | Reproduce long-gate timeout advice, active-worker progress, actual-dispatch metrics and success-time blocker cleanup. |
| Hook and gate performance | #753, #715, #716, #734, #785 | Preserve failures and measure without overlapping test runs. Serial timing initially had one branch-plan-gate p95 failure; its isolated retry passed (9.57 s). No latency guarantee is inferred from that retry. |
| Onboarding/planning | #769, #757, #758 | Documentation-shell plan-gate reproduction, due/stale-plan contract, and early zero-tag guidance while retaining fail-closed checks. |
| Catalog/delivery contracts | #759 | Dedicated C1/C2 specs, exact seed semantics, proof fixtures and releases; then C3/C2b in owner order. |
| Ongoing enhancements | #705, #706, #710, #711, #747 | Retained review PRs and explicit follow-up scope. |
| Longer-term work | #740, #741, #742, #707, #547 | Core reduction, measured scheduling, OMP model resolution, remote gates, connector extraction. |
| Epics | #738, #553 | Reconcile release delivery against remaining cross-repo E2E/acceptance; never close solely because stage checkboxes are green. |

34 issues remain open after removing the verified stale backlog. They represent actual work or owner/consumer dependencies, not a claim of a fully cleared backlog. No merge, release, budget raise, host change or peer-repository write occurred.

