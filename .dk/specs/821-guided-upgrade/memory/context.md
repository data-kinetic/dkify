# Feature memory: 821-guided-upgrade

## Key constraints

- Nick approved dk-auto, staging and building on 2026-10-21. Real installation/fleet changes and memory repairs remain separately reviewed operations.
- Baseline is 15,350 lines; Nick explicitly approved an 18,350 cap (+3,000 total over baseline, via T004 and T022) and local stage closure. Startup/dependency rules are unchanged.
- No nested agent loop, new dependency, version bump or change to main-based/no-release policy.
- Preserve user files/config layers; DK-OS ops is read-only and main-checkout-owned.

## Important context

- Installer already installs upstream and calls setup/sync-all. New value: preview, selection, migrations, durable recovery and guided review.
- Setup purges legacy machine paths unconditionally; do not use it blindly in a recoverable updater.
- Sync ownership is useful, but in-memory rollback and exit zero do not prove alignment. Render checks may hydrate caches.
- T009 added build-aware central-share receipts and legacy equality proof. Shared runtime/hooks affect excluded projects too.
- Stages 1–4 are closed locally. Eighteen of25 tasks landed; T014 is next in Stage5, then T015.
- Proposed `$dk-upgrade` assists alignment; `$dk-memory-audit` recommends repairs without editing by default. Neither exists yet.
- T001-T003 established the baseline and contracts. Stage 3 combined gate: 3,584 passed; serial timing: 46 passed; check green. T011's configured full gate passed 3,674 tests; integrated check/graph are green.
- Core is now18,002/18,350, leaving348. T022 verified the exact approved allocation; T022-B001 is archived resolved. T023 separately fixed the interruption observer race; production checks remain strict.
- T011 proved actual offline dkify/native-PyYAML recovery, controlled live uv interruption, candidate activation and preservation of later tool-environment edits. Its exact measured support matrix is in verification/T011.md. No real installation/fleet state changed.

## Open proof gates

- T012 wired exact-plan consent, fresh all-worktree activity/input checks, dependency/interpreter binding, shared publication and safe post-replacement continuation; T024 corrected operation-specific consent and existing-run precondition/change reporting, independently approved0.97. The minimal T011 helper supplies runtime operations, not project orchestration. Unknown/editable/pip and unmeasured installations remain preview/manual.
- Discovery supports agreeing trusted legacy uv/PEP610 Git receipts without _build.json. T011 preserves unstamped package bytes and the exact retained interpreter; T012 must integrate retained private-wheel provenance through retained_source.
- Preview must run the pinned candidate's versioned pure API; old scaffolding against new templates is not equivalent. Missing target protocol blocks apply.

## Pointers

- [Spec](../spec.md), [research](../research.md), [plan](../plan.md), [model](../data-model.md), [CLI](../contracts/cli.md), [skills/migrations](../contracts/migrations-and-skills.md), [walkthrough](../quickstart.md).
- Ground: `.dk/ground/upgrade.md`.
- [Stage status](../stage-status.md), [tasks](../tasks.md), [allocation evidence](../verification/core-allocation.md), [recovery evidence](../verification/recovery.md). Tasks and stages now exist; resume from the saved owner checkpoint.
- [Actual recovery verification](../verification/T011.md). The allocation is verified; resume `$dk-build --resume 821-guided-upgrade`; T022 is verified; dispatch T013 in Stage5.

Stage4 combinedhead fcdd9019 gate passed3694tests/188.63s including privatecapturedlegacy;46serialtiming/checkgreen. T012findings resolvedbyT024. Stage4 closedlocally, no productionmutation. Migrationseams/reconciliation handoff retained ignored .dk/runs/20261021T122947-6591bd/T013-migration-notes.md.

T013 verified58ee258e/integrated1a231959,3724pass/3optionalskips/309.39s; landedhashes confirmedjudge0.95. FirstoverallgatefailedleadduplicatechangelogH2, baselinefixedaed2dc16/focusedMEMHYgreen. T025 newfollowup prevents forwardapply/resume fromoverwritingrestoredjournalstate; readonlyreproductionconfirmedexit1wrongstate. ThenT014settings/T015freshinstalledvalidation.

T025 verified4e6c8940/integratedaafcf206,3724pass/3optionalskips/257.39s; landedreview0.98. Restoredforwardretries nowstale2/changedfalse withoutartifactwrites; rollbackreplayallowed. Allcritical/highfindingsresolvedorassignedpendingtasks; nextT014 usesexistingredactedconfigreview.


T014 source approved0.93, frozen at run20261021T133700-b27bfb/T014-approved (ignored), +61 core. Two broad focused runs hit existing live-uv interruption test; final retained _virtualenv.pth is zero bytes and fails proven-image comparison correctly. Wave17 officially abandoned before full verify. T026 test-only fixes observation boundary and proves safe partial-file refusal before unchanged T014 retry. No production weakening;18/26 landed.

T026 integrated45b94ec2/tick13c7f14c,3726passed/3optionalskips258.50s; strict partial-file refusal and supportedactualinterruption proven.19/26landed, nextfrozenT014retry.

T014 wave19 firstfullgatefailedstaleCLI known-settings deferred assertion,2747pass112.63s. Row nowexplicitlyownstest_upgrade_cli.py; sourcefrozen unchanged. Freshwave20 fixesnarrowintegrationexpectations,judge+focusedthenfullverify. No newtask/requirement/gate/cap.

T01475019691 integrated8465b800/tickcab8f266,3751pass/3optionalskips171.54s; landedreview0.97. Core18063/18350,287remainingforT015/T016;20/26landed. NextT015 installed-targetvalidation; detailedignoredhandoff .dk/runs/20261021T122947-6591bd/T015-validation-notes.md.

T015d9f86447 integratedb2e4ed89/tickc698b2da; secondfull3770pass3skip210.46s, landedreview0.98. Stage5combined3773pass218.09s plus46serialtiming/checkgreen, closedlocally.21/26landed;18181/18350 leaves169. Stage6T016next; explicitT019 README/featurecontractstatuses scope expanded andjudgeadded. No actualtool/fleetmutation.

T016317b1d13 integrated21fb7ac5/tick4d339f23 firstfull3795pass3skip209.68s;25PTYgreen,sourcejudge0.91. Core18309/18350 leaves41;22/26landed. NextT017/T018 parallel, thenT019/T020. Private/publicrawforwardfixtures inignored .dk/runs/821-forward-public and821-forward-private; evaluatorreads ONLYpublicskill/rawsources, neverprivateexpected/hashes. Leadcomparesreports/sourcebytesafterward.

Wave23 archived for separateT027 contexttruthcatalogcountbaseline: T017firstfullfailed2364pass3skip264.49s;T018notverified. Bothsourceapprovedandfreshsemanticproofpasses(7/10sourcebytes/modes exact), skillhashes664376d4/8fccb997. Exactfiles/manifests ignored run20261021T144345-7338aa/T017-approved,T018-approved. Rootpublicfinalfixtures .dk/runs/821-forward-public/{alignment,memory}, privatebaselines .dk/runs/821-forward-private; no evaluatorreadprivateanswers.22/27landed;T027test-onlynext, thenfreshworkersrestoreapprovedsnapshots.

T027 landed2b407d77;23/27 tasks complete. Next exact approved T017/T018 snapshots, then docs/end-to-end; no unassigned blocker.

Wave25 archived after strict own-tree render and restored source mode failures; source snapshots unchanged. T017premium/T018mid now serialize on declared AGENTS generatedblock; explicit0644 restored bytes beforeverify.

T017 integratedf97a5709;24/27landed. T018 exactsource0644 plus generatedAGENTS next; docs/end-to-end follow.

T018 integrated1b263303;25/27landed, allskillcatalog/restoremodes resolved. T019docs/T020actualUI-fleet end-to-end nextparallel, no unassignedcritical/highfinding.

T019 integrated30b4c376;26/28landed afterseparateT028 addition. T0203scenario diagnosticcandidate archiveda02d66c9, notverified; explicitwarmup mustberemoved afterT028. Newcoldpreviewruntimebug assignedT028: actualwatchdog-I without-B ignoresPYTHONDONTWRITEBYTECODE, independentlyreproduced. No unassignedcritical/highfinding.

T028 integrated201d70ab;27/28landed. T020freshpremium mustremove diagnosticwarmup andaddresspreliminaryreviewtestassertions. Sourcebugresolved, no unassignedcritical/highfinding.

T020 integrated4ffaeafd;all28/28landedandreviewed, no activeblocker/highfinding. FinalStage6 combinedrootgates(inclcapturedlegacy)/check,46serialtiming, localclose andchecklistremain.

All28/28tasks and all6stages are complete locally. Combined3824functional/46serialtiming pass, no skips; checkgreen, no activeblocker/highfinding. Checklist32items verified. Final documentation preflight passed. The build is complete locally; functional source matches tested8256258. Review checklists/pre-merge.md.
