# Proposed remaining core allocation — 821-guided-upgrade

Current authorized cap: **17,350**. Proposed cap: **18,350** (+1,000 additional lines). This proposal is unapplied.

Baseline:15,350. Landed throughT009:16,390. Reviewed T010 worktree:16,715, leaving635 lines under the currentcap. T010 independentreview approved0.91;30 focused journaltests and the configured fullgate passed; verified commit7e4feec7.

| Remaining implementation | Estimated nonblank core lines |
|---|---:|
| T011 actual offline reconstruction and stable helper |350–500|
| T012 consent, fresh input validation, apply/resume/rollback |200–350|
| T013–T015 migrations, settings alignment and validation |225–425|
| T016 terminal review and fallback |100–180|
| Total remaining estimate |875–1,455|

Skills/docs/integration tests do not count toward this runtime estimate. These are estimates, not proven final counts. The proposed cap leaves1,635 lines after the current reviewed journal, allowing the existing full feature without compressing safety code. The final enforced test remains the limit.

Exact proposed gate change in tests/acceptance/test_budgets.py:

```diff
-CORE_LINES = 17350
+CORE_LINES = 18350
```

If approved, record a new owner decision and dedicated allocation task, apply only this numeric change, run its gates and review it. Startup budgets, dependency rules, no-version-bump and no-real-install/fleet-change boundaries remain. No PR/push/merge is granted by this allocation.

Authority: .dk/memory/principles.md reserves budget authority to the owner; .dk/memory/decisions.md records the previous exact17,350 ruling. The agent cannot grant an additional increase itself. With the current limit retained, continue only while tasks fit and stop before exceeding it.

## Measured update after T011

T011 is now verified and integrated: **17,219 / 17,350**, leaving **131**. It used 504 lines, including whole-environment and launcher conflict protection. The full gate passed 3,674 tests and independent review approved 0.95.

Remaining runtime estimate for T012–T016: **525–955** lines. The proposed 18,350 limit would leave 1,131, a margin of 176 over the upper estimate. Estimates remain provisional and the enforced cap decides. The exact +1,000 proposal is unchanged and still requires an explicit owner decision; no increase has been applied.

## Owner response

Nick replied “continue with $dk-build to complete the work” to the concrete 18,350 (+1,000) request. That exact proposal is approved; T022 applies and verifies it. This grants no further numeric increase or other exception.

## Applied

T022 verified `6ec0dc35` with 3,679 tests passed; exact enforced cap is now18,350. No additional authorization is pending for that proposal.
