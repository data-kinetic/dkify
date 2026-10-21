# Changelog

## 2026-10-21 — Research and approval proposal

- Reviewed installer/receipts, registry/worktrees, setup/sync ownership, configuration, doctor, agent surfaces, memory/constitution, historical adoption and size gates at main `1ea45a5539023a11c795fddf99f7caea1d9c6e3c`.
- Researched primary Git, uv and Python documentation; separated documented behavior from recovery experiments still required.
- Wrote specification, research, plan, model, CLI/migration/skill contracts and walkthrough. Recorded significant proposals with explicit non-approved status.
- Recommended milestone 1 before activation: measured allocation and interrupted/offline-recovery evidence, followed by the read-only slice within that allocation.
- Baseline: 147 passed, 6 deselected. No updater implementation, new skill, installation or fleet migration.

## 2026-10-21 — Build approved and planning resumed

- Nick approved dk-auto, staging and building. Recorded four reversible assumptions and kept real-machine mutation consent and core/dependency limits unchanged.
- Split execution into six stages, with an explicit measured owner-allocation stage between feasibility and production additions. Declared 20 tasks; graph check is clean and the first wave has two independent experiments.
- Jev is not configured; full manual FR/SC coverage and artifact consistency review replace connector coverage.

## 2026-10-21 — Stage 1 wave 1 landed

- T001 and T002 passed task verification and merged through swarm 20261021T071848-598177; user drafts were restored from the pre-flight stash.
- T001 independently approved. T002 actual uv experiment passed 14 scenarios; review is in progress. No core/runtime budget or real installation changed.
- Next: T003 foundation contracts, followed by stage review/gates and the measured allocation decision.

## 2026-10-21 — Stage 1 tasks verified; owner checkpoint

- T003 landed through swarm 20261021T072529-f3d5e8. All three Stage 1 tasks passed first verification and independent review; no escalations or corrective task rows.
- Combined-head full gate: 3,466 passed (run 20261021T073151-17c4bb). Serial timing: 46 passed. dkify check and graph check passed; later edits are planning/evidence only.
- Scope accounting explicitly adds later packaged schema copies to T010; no runtime files were added or budget gates changed.
- Actual uv recovery experiment and contract vectors are bounded evidence, not a production updater or real dkify support claim. All four original root drafts match their pre-flight bytes.
- Stage 1 remains ready for closure under build.autoclose=ask; T004 allocation remains unsigned. Saved build checkpoint and removed this build's auto-nudge marker. Resume after owner decisions; see verification/stage1.md.

## 2026-10-21 — owner unblocked the build

- Nick approved local stage closure and the offered 17,350-line cap (+2,000). Local build.autoclose is now local; no startup/dependency limit or real-upgrade permission changed.
- Closed Stage 1 locally with its green integration/timing/check evidence; no PR/merge claimed. T004 is unheld and declares the exact budget test change.

## 2026-10-21 — Stage 2 closed, production work unblocked

- T004 recorded the signed owner ruling and exact 17,350 cap; verification and independent review approved it. Full stage gate run 20261021T082433-3d2a8a and dkify check passed.
- Closed Stage 2 locally; no PR or merge claimed. Archived T004-B001 verbatim with resolution evidence.
- Read-only install metadata and primary packaging specifications established the legacy PEP610/uv provenance fallback and actual-distribution recovery approach. contracts/implementation.md records shared seams and proof boundaries.
- T005 declares the diagnostic catalog; T007 explicitly owns renderer no-hydration support. Next: parallel doctor/discovery, then pure target preview and check/plan CLI.

## 2026-10-21 — Stage 3 discovery wave

T005/T006 landed through verified swarm 20261021T082809-314e0f. T005 independent review approved; T006 review requires T021 before preview/CLI. Three findings are assigned without amending verified commits. Four untracked user drafts restored. No machine runtime or registered project changed.

T021 landed through swarm20261021T084035-2e5aae:48 focused tests plus configured full verification passed; independent review approved0.94. All three discovery review findings resolved. Net core315 lines beyond baseline, cap17350 retained.

T007 pure inventory/target-owned preview landed af20e4de (integrated b8c1147a), full gates passed and independent review approved0.88. Core16062/17350 (+397task,+712feature),1288 remaining. Read-only protocol runs target -I -B; pure render disables hydration; schema codes synchronized. No real project/runtime changes.

T008 check/plan CLI landed6664be4f (integratedf5179a46); independentreview approved0.95. Third taskverify passed3584 tests/134.01s. Firstred: pytest basename collision, fixedbynew acceptancefilename test_upgrade_cli.py. Secondred: startup budget loaded metadata, fixedbylazy import. Limits/gates unchanged. Core16254/17350,1096 remaining. Userdrafts restored; no realruntime/fleet mutation. OpenStage4 declarations now include actual provenanceproducer and reusable bootstrap durablewriter; tasksremainwithinapprovedfeature.

## 2026-10-21 — Stage3 exit

Full combined gate3584 tests and serial timing46 tests passed; check/graphgreen. Closinglocally perNickapproval; notmerged. No runtime/fleet state changed.

## Stage 3 review — 821-guided-upgrade

- **Tasks**: 9 · **attempts**: 11 (1.22 per task)
- **First-pass rate**: 89% (8/9)
- **Median time per task**: 6.0m
- **Escalations**: 0

### Gate failures

- `pytest` × 2

### Jev vs gates

Agreement: **—** over 0 decisive verdict(s) (0 uncertain, 0 judged in all).

| Jev \ gates | green | red |
|---|---|---|
| pass | 0 | 0 |
| fail | 0 | 0 |
| uncertain | 0 | 0 |

### Lanes

| lane | attempts | succeeded | rate | median |
|---|---|---|---|---|
| mid | 5 | 3 | 60% | 3.6m |
| premium | 6 | 6 | 100% | 6.7m |

### Nudges

Sent 0, delivered 0, followed by progress 0; named target acted on 0 of 0; handed off 0; held 0; model calls avoided (no change) 0; median generator —.

### Open blockers

- none


T009 landed50044001 (integrated3e34d7f0), fullgatepassed/independentreviewapprove0.93. One ownedverify was intentionallyinterrupted beforecommit toallowlegitimate uvhardlinked buildstamp;89focusedtests passedafterfix andfullverifythenpassed. Source/share identity/preservedcache/publicationbackup APIs exposed. Core16390/17350,960remaining; actualinstallation/fleetunchanged.

T010 landed7e4feec7 (integratedd52867a0), fullgatepassed161.0s/independentreviewapprove0.91,30focusedjournaltests. Core16715/17350,635remaining. NewT022 is heldpendingexplicitownerdecision for18350 (+1000); exactunappliedproposal recorded. T011 maycontinuewithincurrentcap; T012 waitsT022. No actualUVinstallation/fleet mutationenabled.

## 2026-10-21 — T011 actual recovery and owner checkpoint

T011 landed `d070df4e` (integrated `8375289d`, tick `16972a89`), first full verify green: **3,674 passed in 186.63s**, run `20261021T093930-ce88b8`. Independent judge approved 0.95 after a broken-root-link regression fix. Actual offline legacy/native reconstruction, both measured live uv interruption variants, actual candidate build/activation/old restoration and whole-environment/launcher edit protection passed. See verification/T011.md for exact support limits and local proof location.

Core **17,219 / 17,350**, +504 this task, 131 remaining. Integrated check and graph are green. Real installed source/package digest and all four pre-existing drafts are unchanged. No PR or remote merge.

Build stopped at the explicit owner decision T022-B001: proposed **18,350 (+1,000)** remains unapplied. Twelve of 22 tasks landed, zero runnable; T012 and downstream tasks await the allocation ruling. Stage 4 remains open. Safe continuation/publication/runtime-input seams are assigned to T012 and recorded in build-plan.md; no full upgrade workflow is claimed complete.

## 2026-10-21 — Resume approval and integration findings

Nick approved the exact18,350 proposal by continuing dk-build in response to its request. T022 independent review approved0.98. Attempt1 found the root dev venv used a group-writable Homebrew ancestor; recreated that ignored venv offline with existingmanaged3.14.7, preserving code/tests/lockfiles. The focused recovery test passed. Attempt2 found live-test observer read_private racing atomic state replacement. Added T023 test-only follow-up before retrying T022, preserving production refusal semantics and every proof assertion. No cap has been applied or task marked done without a green verify.

T023 landed4bb47e42/integrated95a482da, firstfullgate3679passed/163.76s andjudgeapprove0.98. Preciseobserverrace retry only; productioncode/assertionsunchanged. Copiedcompletelegacyfixture had been flattened by swarmmirror; restoredprivateinput symlinks fromcapturedmanifest, fullfile22passed. Removedworker scratchfixtures afterproof beforemerge. Recordedlocalfeedback95d8e5564a46c0bf; noexternalreport sent. Rootprivatefixture repaired aftermerge, fourdraftsunchanged.

T022 verified6ec0dc35:3679passed/160.88s, judgeapproved0.98. Exact18,350 cap is nowenforced, leaving1131 lines. Sourcecode unchanged byallocation; startup/dependency/actual-upgrade/PR boundaries retained. Fourteen of23 taskslanded; dispatchT012 premium next.

## 2026-10-21 — T012 integrated; T024 review follow-up

T012 aba054be integrated6e7412c6, tick19f10fde. First configured gate:3685 passed/3optionallegacy skips/211.71s. Focused258 passed/3skipped; actual direct retained-controller/SIGTERM143 proof passed. Core17675/18350 (+456). Judge changes_required0.95 creates T024 for operation-specific consent and existing-run precondition/change semantics. No approval or Stage4 completion claimed. No runtime/fleet mutation; drafts restored with baseline hashes.

## 2026-10-21 — close Stage4 locally

T0246e65e7e3 integrateda43fa0e8/tickfcdd9019; firstverify3691passed/3optionalskips/186.35s. Landedreviewapprove0.97 resolves both T012 findings. Combinedheadfcdd9019 fullgate3694passed/188.63s (20261021T125749-974e11),46serialtiming/checkgreen. Localclosure: gates and check green, not merged. Core17773/18350 leaves577. Sixteenof24landed; nextT013. No runtime statechanged; drafts preserved. No newownerdecision.

### Recorded report review

## Stage 4 review — 821-guided-upgrade

- **Tasks**: 16 · **attempts**: 20 (1.25 per task)
- **First-pass rate**: 88% (14/16)
- **Median time per task**: 7.9m
- **Escalations**: 0

### Gate failures

- `pytest` × 4

### Jev vs gates

Agreement: **—** over 0 decisive verdict(s) (0 uncertain, 0 judged in all).

| Jev \ gates | green | red |
|---|---|---|
| pass | 0 | 0 |
| fail | 0 | 0 |
| uncertain | 0 | 0 |

### Lanes

| lane | attempts | succeeded | rate | median |
|---|---|---|---|---|
| mid | 5 | 3 | 60% | 3.6m |
| premium | 15 | 13 | 87% | 7.0m |

### Nudges

Sent 0, delivered 0, followed by progress 0; named target acted on 0 of 0; handed off 0; held 0; model calls avoided (no change) 0; median generator —.

### Open blockers

- none


## 2026-10-21 — Correct review-log heading baseline

T013 first configured verify failed the own-tree MEMHY test on duplicate raw report H2 headings in this lead-maintained changelog (1,069 passed/3skipped beforestop). Migration source had no failing test; approved frozen source retained in refs/dkify/attempts/20261021T130331-00465e/T013. Rename report headings by stage, keep all report evidence, record lesson and rerun focused MEMHY before fresh T013 retry. No test/gate/source weakening. Wave14 archived failed and worktree removed; no migration code landed.


## 2026-10-21 — T013 integrated; T025 lifecycle follow-up

T01358ee258e integrated1a231959/tickb0b12f37;3724pass/3optionalskips/309.39s in20261021T132128-75cbd5. Twooverallverifies:firstleadMEMHYbaselinefailure, secondgreenunchangedsource. Landedjudge0.95 confirmsall3frozenhashes. Core17989/18350 leaves361. NewT025 tracksconfirmedrestoredjournal forwardretry misclassification; thenT014/T015. Stage5open,17of25landed. Fourdrafts matchbaseline; no runtime/fleet mutation.


## 2026-10-21 — T025 integrated; settings next

T0254e6c8940 integratedaafcf206/tickcdddebe5. Firstgate3724passed/3optionalskips/257.39s; landedjudge0.98. Forwardrestoredrun retriesstale2/changedfalse preserveartifacts andruntime, repeatedrollbackavailable. Core18002/18350 leaves348. Eighteenof25landed; Stage5open, nextT014. No runtime/fleet mutations; drafts preserved.


## 2026-10-21 — T014 frozen; explicit T026 test boundary

T014 settings review approved0.93 after parent-table origin and locked-unknown controls;25 settings cases pass. Broad focused final239pass/3skip/1failure26.16s: interrupted uv left zero-byte _virtualenv.pth, correctly rejected by strict recovery. Isolated case passed1.57s but does not negate retained failure. Wave17 abandoned before full verify; exact approved files/manifest/proof archived in ignored run20261021T133700-b27bfb. T026 separately owns test-only observation and explicit unrecognized-partial refusal; no production/gate weakening. Core remains18002 until T014 lands; pending18063 leaves287. No runtime/fleet mutation.


## 2026-10-21 — T026 verified; settings retry

T026f00c243b integrated45b94ec2/tick13c7f14c. Firstfullgate3726passed/3optionallegacyskips258.50s, sourcejudgeapprove0.93. Actualincompletecompatibleinterruption +precisepartialfilerefusal controls; no production/gatechange. Core18002/18350;19/26landed. ExactfrozenT014retry next, no runtime/fleet mutation.


## 2026-10-21 — T014 CLI assertion scope correction

Wave19 firstT014fullverify run20261021T140004-d81437 failed after2747passed/112.63s on test_upgrade_cli.py:342, hardcodedexit1/partial because settings were deliberatelydeferred. Exactapprovedproductionsource and54focusedtests/3skips passed. Attemptref retained; wavearchived/restoredstash. ExpandonlyunlandedT014row to ownCLIacceptancetest, updateknownreviewcompletion assertions while preservingunknown/manualcontrols; independentre-review beforesecondfullverify. No source/gateweakening orruntime/fleetmutation.


## 2026-10-21 — T014 complete; fresh validation next

T01475019691 integrated8465b800/tickcab8f266. Secondoverallfullgate3751passed/3optionallegacyskips171.54s;48focusedgreen; landedjudge0.97 hashesconfirmed. Exactproductionpatch unchangedthroughscopecorrection. Core18063/18350 leaves287;20/26landed. T026rootcapturedlegacyproof also passedisolated13.53s. Fouroriginaldraftshashes preserved; no realinstallation/fleetmutation.


## 2026-10-21 — Stage5 closed locally

T015d9f86447 integratedb2e4ed89/tickc698b2da;3770pass3optionallegacyskips210.46s, landedjudge0.98. Combinedheadc698b2da full3773passed218.09s run20261021T142739-686f36; check/46serialtiminggreen. Localonly, notmerged. Core18181/18350,169remaining;21/26landed. T016next; T019nowexplicitlyownsREADME/featurecontractstatus corrections andgetsjudge. Jevnotconfigured; independentdk-judge approvals recorded separately. Fouruserdrafts unchanged; no runtime/fleetmutation.

## Stage5 review — 821-guided-upgrade

- **Tasks**: 21 · **attempts**: 28 (1.33 per task)
- **First-pass rate**: 76% (16/21)
- **Median time per task**: 8.4m
- **Escalations**: 0

### Gate failures

- `pytest` × 7

### Jev vs gates

Agreement: **—** over 0 decisive verdict(s) (0 uncertain, 0 judged in all).

| Jev \ gates | green | red |
|---|---|---|
| pass | 0 | 0 |
| fail | 0 | 0 |
| uncertain | 0 | 0 |

### Lanes

| lane | attempts | succeeded | rate | median |
|---|---|---|---|---|
| mid | 8 | 5 | 62% | 5.0m |
| premium | 20 | 16 | 80% | 6.5m |

### Nudges

Sent 0, delivered 0, followed by progress 0; named target acted on 0 of 0; handed off 0; held 0; model calls avoided (no change) 0; median generator —.

### Open blockers

- none


## 2026-10-21 — T016 verified; skills next

T016317b1d13 integrated21fb7ac5/tick4d339f23;firstfull3795passed/3optionallegacyskips209.68s,25PTY3.13s,sourcejudge0.91. SharedengineTTYflow restoresbeforeconsent/exec; JSON/pipes/signals bounded. Core18309/18350 leaves41;22/26landed. Nextparallelskillswithindependentsemanticforwardtests; T020actualterminalfleetintegrationstillpending. Userdrafts preserved; no realtool/fleetmutation.


## 2026-10-21 — Skill semantic proofs; T027 exact catalog test

T017109focused, finalfreshalignmentreviewall7sourcebytes/modes exact andhiddenoriginscorrect, judge0.95. T018110focused, finalfreshauditall10sourcebytes/modes exact,sixqualifiedfindings/localoverride/history/manualenforcement/redactioncanary andwithheldevidencelimits,judge0.94. Firstalignmentforwardmissedhiddenfiles; memorypreflightfixturelabelremoved andgenericredactionmisses fixedwithtestedrecipebeforefinalfreshproof. Allpriorreports retainedprivately; no actualmemorychanges.

T017firstfullgatefailedstale16skill countafter2364pass3skip264.49s;T018neverfullverified. Wave23archived/stashrestored, exactapprovedsnapshots retained. Addtest-onlyT027(phase8) derivingstrictmissingcountfromrenderedfilesbeforedeletion; thenexactskillsretry. Core18309/18350 unchanged;22/27landed; userdrafts preserved.

## T027 catalog consumer verified (2026-10-21)

Verified2b852945/integrated2b407d77/tick0ede5d5e; 13focused and3795fullpassed/3optionallegacy skips228.19s, judge0.99. Actual positive rendered count replaces stale16literal; hooks/registry/repair assertions unchanged. No core/runtime changes. Next exact skill snapshots.

## Skill catalog ownership and mode replan (2026-10-21)

Both wave25 fullgates stopped after1084passed: AGENTS generated list lacked the added skill, atomicrestore0600 differed from installed0644. Strict gates and approved archives unchanged. Failedattempts/logs retained; waveaborted/stashrestored. Add generatedAGENTS ownership tobothunlandedrows; T018needsT017, T017premium escalation, explicit0644 restore. No core/gate/cap change.

## T017 alignment skill integrated (2026-10-21)

55e37d97 integratedf97a5709/tick54ac2518, full3805passed/3optionalskips225.61s. Final114focused includingactualoffline/dogfood, exact0644 source/catalogjudge1.0 andsemanticreview0.95. First two fullattempts retained; final sourcewording unchanged. Leadforwardfixture7sourcebytes/modes exact, reportretained verification/T017-forward-review.md. No realruntime/fleet/home changes.

## T018 memory audit skill integrated (2026-10-21)

980d3b16 integrated1b263303/tick72c39710, full3816passed/3optionalskips266.18s. Final121focused includingoffline/dogfood; exactsource/modes/catalogjudge1.0, semantic0.94. Freshrawfixtureaudit preservedall10sourcebytes/modes andproducedsixqualifiedfindings usingtestedisolatedredactingreader. Conservativelywithheld normativecredentialline disclosed, no hiddenevidencereconstructed. Finalreport verification/T018-forward-review.md. Earlierreader/fixturepreflightfailures andfullgate mode/catalogfailure retained, notcountedasfinalsuccess. No core/runtime changes.

## T019 integrated and cold-preview follow-up (2026-10-21)

T019b72a3574 integrated30b4c376/tickd442a148,3816fullpassed/3optionalskips245.34s,158focused, judge0.94. Ninecurrentdocs updated; AGENTS exactunchanged. Rootignoredlocalrender10surfaces+.sync only, no registry/setup/hydration.

T020 actualxterm/dumb/automation diagnostic3passed withtemporaryexplicitwarmup; candidatea02d66c9 archivedbeforeofficialabandon, nofullverify. Coldfirst--plan separatelyadded_virtualenv.pyc despiteenv1 twice; rootfreshvenvconfirmedwatchdog-I without-B cause. AddT028 separatecode/testrow (no extra corelines), strictcoldCLI+realprocess regressions andjudge beforefreshT020 withoutwarmup. Wave28mergedT019only/stashrestored, unverifiedT020worktreeofficiallyremoved.

## T028 cold-preview watchdog fixed (2026-10-21)

Verifiedd243436b/integrated201d70ab/ticka5f7dbb4;3818fullpassed/3optionalskips268.74s,65focused148.26s, landedjudge0.99. Actualcoldvenv .pth andinstalledfirstplan failures provedbeforefix, strictfullruntimebytes/modes equalitypassedafter-B. Initialtestexitexpectationcorrectedbeforeindependentstrictacceptance redproof. Watchdoglifecycleunchanged; no extra corelines. FreshT020withoutwarmupnext; preliminaryreviewstrengthens machine/user/action/settings/skillbytes/recovery assertions.

## T020 complete cold workflow integrated (2026-10-21)

Verified1489ad22/integrated4ffaeafd/tickb778e2b6, firstfull3821passed/3optionallegacy skips483.17s, judge0.95. Threefreshactualcoldxterm/dumb/automation scenarios passed0skips. Earlierdiagnosticwarmup removed, allfourpreliminaryreviewcorrections proven. Onlydeclarednewtestfile504lines, no production/docs/fixturechanges. All28taskslanded; finalStage6 combinedrootgate/check/serialtiming/localclosure/checklistpending.

## Stage 6 local closure (2026-10-21)

All28tasks landed and reviewed. Combined head8256258:3824passed/no skips in467.80s, run20261021T155904-d128b4;46serialtiming anddkifycheckgreen. Core18309/18350. Stage6closedlocally, pipeline done; no realruntime/fleet upgrade or remote merge. Checklist32items have concrete evidence. Final documentation preflight and completion commit remain. Localfeedbackdraft12incidents prepared withoutsending.

## Stage 6 review (2026-10-21)

- **Tasks**: 28 · **attempts**: 38 (1.36 per task)
- **First-pass rate**: 75% (21/28)
- **Median time per task**: 8.4m
- **Escalations**: 0

### Gate failures

- `pytest` × 10

### Jev vs gates

Agreement: **—** over 0 decisive verdict(s) (0 uncertain, 0 judged in all).

| Jev \ gates | green | red |
|---|---|---|
| pass | 0 | 0 |
| fail | 0 | 0 |
| uncertain | 0 | 0 |

### Lanes

| lane | attempts | succeeded | rate | median |
|---|---|---|---|---|
| mid | 16 | 10 | 62% | 5.5m |
| premium | 22 | 18 | 82% | 6.5m |

### Nudges

Sent 0, delivered 0, followed by progress 0; named target acted on 0 of 0; handed off 0; held 0; model calls avoided (no change) 0; median generator —.

### Open blockers

- none

## Build complete (2026-10-21)

All 28 tasks and six stages are complete locally. The final combined gate passed 3,824 tests with no skips, all 46 serial timing checks passed, and dkify check/graph/documentation preflight are green. All 32 pre-merge checklist items have evidence. Core remains 18,309/18,350. Independent review findings are resolved; Jev was not configured. Four original user draft hashes match their baseline. Feedback draft contains 12 machine incidents and was not sent. No real tool/fleet upgrade, push, PR, release or version bump was performed for this feature. Next: review the completed branch and checklist.
