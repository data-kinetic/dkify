# Build execution plan: 821-guided-upgrade

Complete locally: all 28 tasks are landed and independently reviewed; all six stages are closed. The combined gate passed 3,824 functional tests and 46 serial timing checks with no skips. dkify check and documentation preflight pass. All 32 checklist items have evidence. Core:18,309/18,350. No active feature blocker or critical/high finding.


## Stage 1 — Setup and feasibility

- Wave 1: T001 mid→premium and T002 premium, parallel in separate worktrees; no shared declared paths. Lead coordinates and reviews rather than implementing during the wave.
- Wave 2: T003 mid→premium, serial after both experiments. Define contracts from observed recovery limits rather than assumed atomicity.
- Judge review: T001 allocation evidence, T002 isolated install/failure behavior and T003 contract/fingerprint boundaries.
- Hotspots: shared uv/global environment variables, private output paths, process teardown, inaccurate recovery claims. Read install.sh, proc.py, scaffold.Transaction/setup and budget gates before work.
- Exit: full configured gates and check; no real runtime/config/registry mutation. Then record the concrete allocation decision required at T004.

## Stage 2 — Owner allocation

- T004 premium; explicit operator gate, never auto-filled. No worker should infer an increase from the build request.
- Review exact cap/reclaim scope and install support evidence. If reclaim changes file ownership, replan only open stages first.

## Stage 3 — Read-only preview

- T005 premium and T006 premium in parallel; T021 premium after T006, T007 premium after all three, then T008 mid→premium serial.
- Judge all five: doctor output compatibility and preview nonmutation are critical-path/hotspot behavior.
- Hotspots: doctor/scaffold/config, registry/worktrees, target provenance, render cache hydration and canonical plan inputs.
- Run the read-only command end to end earliest; no apply mode before Stage 4.

## Stage 4 — Recoverable activation

- T009 premium → T010 premium → T011 premium → T012 premium serial. T009 now explicitly owns upgrade.py provenance producer wiring and existing layer/override compatibility fixtures; T010 owns bootstrap.py durable writer so T011 can reuse it in its stable snapshot.
- Judge all: share freshness, backups, locks, external helper, signal teardown, offline old-runtime reconstruction and stale-plan consent checks.
- Hotspots: paths/scaffold/init receipt fast paths, process groups, mode/byte preservation, recovery journal state transitions.

## Stage 5 — Repository alignment

- T013 premium → T014 premium → T015 mid→premium serial because the coordinator is shared.
- Judge all: preserve edited output/user policy, honor server locks, retain trust/manual outcomes and true legacy refusal.
- Hotspots: config origins, ownership record corruption, per-root active/dirty state and rollback format dependencies.

## Stage 6 — Terminal, skills and integration

- T016 mid→premium serial; T017 mid→premium and T018 mid→premium parallel; T019 mid and T020 premium parallel after skill phase.
- Judge T016, both skills, T019 and T020. Check that the UI cannot bypass engine consent and that audit recommendations never mutate source memory by default.
- Hotspots: PTY/resize/fallback/JSON behavior, skill adapters/lint, dependency/startup/core budgets and all-eligible fleet outcome accounting.

## Stop/authorization boundaries

Nick approved local stage closure on green gates/check and the 17,350 core cap on 2026-10-21. No push/PR/merge is enabled. No additional budget increase, new dependency, actual installation or real fleet upgrade is implicitly authorized. T004 records the concrete owner allocation; startup/dependency and real-upgrade consent constraints remain.

## Re-analysis after discovery review

T005 passed and was independently approved. T006 passed its full gate but review requires T021: isolate Git lookup from app configuration, reject external launcher symlinks, and validate staged cache through bytes/detached HEAD without executing cached Git metadata. T007 depends on T021 and now owns diagnostic schema synchronization and producer controls. All 14 FRs/seven SCs remain covered; graph check is required before dispatch. T007 must avoid `git status` for pure dirty checks: a synthetic probe proved clean filters execute despite GIT_OPTIONAL_LOCKS=0; use index/tree records and direct blob hashing instead.

## Re-analysis before activation

Stage3 tasks T005-T008/T021 landed and independently approved. T008 acceptance output was renamed test_upgrade_cli.py after an actual pytest basename collision; future T012 references follow the actual path. T008 startup regression was fixed by lazy metadata import, preserving the original budget test. T009/T010 serialize on upgrade.py, with explicit source receipt wiring, declared compatibility fixtures and shared stable durable-writer ownership. No new requirement, dependency, cap or gate change. All14 FR/sevenSC coverage remains; no unassigned critical/high finding.

T019 explicitly owns the repo AGENTS.md generated block, which must list the two new canonical skills after T017/T018. Update through pure rendering/Transaction for this root only; never register/sync real fleet or overwrite maintainer policy. CLAUDE.md is already only @AGENTS.md.

T009 verified:source/share producer and legacy equality proof implemented;16390 core/960remaining. T019 also owns source-grounding refresh because VERSION-only facts changed. Re-analysis: no newcritical/highfinding, dependencies/14FR/sevenSC coverage unchanged; graphcheck beforeT010 dispatch.

## Re-analysis after durable journal

T010 approved/verified,+325core,16715/17350. Remainingimplementation estimate875–1455 exceeds635headroom; ownerproposal18350(+1000) ispending, neverinferredfromold17350grant. NewheldT022 records exactallocationonlyafterapproval; T012 dependsT022. T011 mayproceedwithinexistinglimit. All14FR/sevenSC coverage remains; oneexplicitoperatorblockerT022-B001,nounassignedcritical/highcodefinding. T011 actualoldpackage muststaybyte-identical; nostampadditionduringrecovery. Candidatebuild usesseparatecopy ofreviewedcache.

## Re-analysis after actual recovery

T011 passed its first full verify (3,674 tests) and independent review (0.95); integrated core is 17,219, leaving 131 under the unchanged cap. Actual legacy/native recovery, both measured interpreter interruption paths, candidate activation, immutable cache and whole-environment preservation are proven within the narrow support matrix in verification/T011.md. All remaining tasks wait on the explicit T022 owner gate; no runnable task remains. Stop at that decision and resume T022/T012 after a ruling. No stage closure is claimed.

T012 must keep orchestration outside the replaced environment: use a fully retained controller/dependency snapshot or a verified target continuation capability. The pure preview protocol alone does not prove target resume support. It also owns explicit reviewed machine-share/shim actions and stale dependency/interpreter binding. These are assigned integration responsibilities, not completed T011 behavior. An ignored detailed handoff is retained at `.dk/runs/20261021T093710-380b2f/T012-integration-notes.md`.

## Resume after owner response

Nick approved the concrete 18,350 (+1,000) proposal by instructing continued dk-build completion in direct response to that request. T022 is runnable and will be implemented locally as a tiny setup change, independently reviewed, then T012 premium serial. Remaining stage strategy/reviews are unchanged. Manual coverage pass: all14 FR/seven SC remain assigned; no critical/high finding. Jev is not configured. Existing isolated-proof and continuation boundaries remain.

## T022 gate findings and T023 follow-up

T022 attempt1 exposed an unsupported group-writable Homebrew base interpreter in the root development venv; recreated only that ignored dev venv offline with the already-installed managed3.14.7 and the focused failure passed. Attempt2 exposed an observer-only race reading runtime-state.json during atomic replacement. Add T023 premium/test-only before T022; production read_private remains fail-closed. T023 must retry only the explicit replaced-artifact observation race and retain actual live uv/PGID/overlap/offline proof. No timing sleeps, test skips or weakened assertions. Judge before fullverify. Existing T022 approval remains valid; cap is unapplied pending gates.

T023 is verified/integrated; observerrace resolved with3679tests andjudge0.98. Currentmanageddevinterpreter matches supported secure ancestry. Keep optionallegacyinputs outofswarmmirroring: remove copiedscratchfixtures afterproof beforemerge, retaincompactresults. Rootprivatefixture repaired; T022 exactcap retry next.

T022 verified6ec0dc35 onthirdattempt afterseparate environment/observer prerequisites:3679tests/160.88s, judge0.98. Allocation now18,350. T012 premium next, target200–350 corelines; measure delta and reuse existing APIs withoutcompression.


## T012 review follow-up

T012 verified aba054be (3685 passed,3 optionallegacy skips,211.71s), integrated6e7412c6/tick19f10fde. Judge changes_required0.95: rollback must preview restoration/backups/conflicts and resume remaining scope; existing-run stale/activity refusals must preserve stable diagnostics/exit2 and per-invocation changed. Add T024 premium in Stage4 needsT012, same three owned files, independent re-review required. Stage4 remains open. All14FR/sevenSC assigned; no unassigned coverage/dependency finding. Jev notconfigured. Remaining core675; reuse APIs/readability, no further cap grant.

## Stage4 exit re-analysis

T024 verified6e65e7e3/integrateda43fa0e8; landedjudgeapprove0.97 resolves T012. Combinedgate3694passed/188.63s,46serialtiming/checkgreen, closedlocally. All14FR/sevenSC remainassigned; graphclean, Jevnotconfigured. T013 must reconcile only proven project postimages (including directoryhash/inputmembership/dirty effects), preserve unknownownershipmetadata and safecreatedparents. Use captured targetpreview, no opscopy/hydration/unapprovedwrites. No newscope/cap/dependency.

T013 preverifyapproved0.95, frozenpendingcore17989(+216). Firstfullverify hit leadchangelog repeatedreviewheading baselineMEMHY, not migrationtestfailure. Wave14 archived; stage-specificreportheadings fixbaseline. Retryexactapprovedsource in freshwave15 after focusedown-treecheck. Scope/gates/cap unchanged.

## T013 landing and restored-run follow-up

T01358ee258e integrated1a231959/tickb0b12f37, fullretry3724pass/3optionalskips/309.39s, landedreviewapprove0.95. Add T025 mid(premiumfallback), sameStage5 afterT013/beforeT014, torejectforwardretriesofrestoredjournals beforeanyartifactwrite andundercontrollerlock. Isolatedreal-fresh_plan reproductionprovedexit1/recovery-required overwrittenstate forapply/resume; expectedstale2/changedfalse/restoredpreserved. ClosedStage4 staysimmutable. T025 explicitlyownsupgrade.py/CLIacceptancetest; T014 needsT025. All14FR/sevenSCassigned; no unassignedcritical/highcoveragefinding, Jevnotconfigured. No cap/dependency/gatechange.

T025 landed4e6c8940/integratedaafcf206,firstgate3724pass/3optionalskips257.39s; landedreview0.98. A7 resolved. T014/T015/T016 reuseconfigreview/doctor/commonplanUI; all14FR/sevenSC assigned, no dependency/cap/gatechange.


## T014 review and T026 interruption boundary

T014 source approved 0.93; 25 settings controls passed, but two broader focused runs failed live uv reconstruction. The final retained fixture has an existing zero-byte _virtualenv.pth where the proven image requires different bytes. Strict recovery correctly refused it. Wave17 abandoned before full verify; exact three approved files and manifest retained in ignored run20261021T133700-b27bfb/T014-approved. Add T026 test-only in Stage5 before T014: retain actual live uv/session/lock/watchdog evidence, observe an image-compatible interruption point rather than assuming pyvenv.cfg proves all existing files, and explicitly prove zero-byte/unrecognized partial-file refusal without artifact mutation. Do not claim arbitrary partial-write automatic recovery. No production check, gate, cap or dependency change. T019 must document this measured boundary. All14FR/sevenSC remain assigned; graph check and focused MEMHY required before prepare.

T026 verifiedf00c243b/integrated45b94ec2,3726passed/3optionalskips258.50s, sourceapprove0.93. A8 resolved. Coreunchanged18002; restoreexactT014approvedfilesaftertaskbegin innewwave19, no remainingunassignedcritical/highfinding.


## T014 CLI integration ownership correction

T014 wave19 exactapprovedthreefiles focused54passed/3skipped. Firstoverallfullverify failed after2747passed/112.63s because actualCLI integration hardcoded settings deliberately deferred (exit1/partial). The new fully classified known machine review correctly completes; retain strict partial behavior for unknown/unsupported cases. Officially archive wave19 and expand unlanded T014 row to own tests/acceptance/test_upgrade_cli.py so concrete expectations can assertcomplete/verified/idempotentresume without weakening unresolved-case controls. Production source remains frozen and hash-bound; freshpremiumworker/judge validates narrow testchanges before secondoverallfullverify. No newrequirement/cap/gate; graphcheck/MEMHYbeforeprepare.

T014 verified75019691/integrated8465b800,3751pass/3optionalskips171.54s; landedreview0.97. Exactsourcefrozen, explicitCLIintegration corrections passed48focused. NextT015 safeinstalledtargetdoctor/sync proof plushonestrootoutcomes. All14FR/sevenSCassigned; no newcritical/highfinding/cap/dependency/gatechange.


## Stage5 exit and documentation scope re-analysis

T015 d9f86447 integratedb2e4ed89, secondfull3770pass/3optionalskips210.46s; landedjudge0.98. Combinedheadc698b2da full3773pass218.09s includinglegacyfixtures, check/46serialtiminggreen, Stage5closedlocally. NextT016 with169headroom, no cap/dependency/gatechange.

T019 explicitlyaddsREADME andfeatureCLI/migration/diagnostic/data-model descriptions: stale pending/proposed headers and roadmapTOML/folderautomation mustnotclaimunshippedsupport. Currentimplementationpreserves/classifiessettings andmanuallegacyroutes, automaticownedmodernfileactions only. Keep researchas historical, source/releasepolicy unchanged. JudgeT019 publicsupport/groundingclaims. All14FR/sevenSC assigned, graphcheckrequired; Jevnotconfigured.

T016317b1d13 integrated21fb7ac5/tick4d339f23, firstfull3795pass/3optionalskips209.68s; sourcejudge0.91. RealPTY25cases pass; terminalrestorebeforecommonconsent/actualharmless execproven. T020 explicitlybridges UIcomponentproof to actualisolatedfleet partial/recovery. NextparallelT017/T018, eachownskilltests only; independentfresh-agent rawfixture semanticproofbeforefullverify. No cap/dependency/gatechange.


## Skill forward tests and T027 consumer regression

T017 revisedcanonical664376d4 passes109focused andfreshforwardall7sourcebytes/modes exact, origins/constraints observed, judge0.95. Firstfullgate run20261021T144406-23bddd failed after2364pass3skip264.49s solelycontexttruth fixed16skill expectation. T018 final8fccb997 passes110focused, newtestedisolated redactingreader/canary; freshauditall10sourcebytes/modes exact, sixqualifiedfindings, hiddenauthority/history/localoverride/enforcement/secrethandling andwithheldevidencelimit observed, judge0.94. NoT018fullverify yet. Earlierforwardreader gaps andfixturelabelpreflight retainedprivately; sourcechanges/readerscorrectedbeforefinalproof.

Wave23 officiallyarchived: T017failedattemptref retained, T018abandonedbeforeverify, both exactapprovedsnapshots/manifests retained ignored run20261021T144345-7338aa/{T017,T018}-approved. AddT027 owns ONLYtest_context_truth.py beforebothskills. Comparemissingcountstrictlywith actualrenderedSKILL.md count capturedbefore deletion, assertpositivecount, retainhook/unregistered/repairassertions; no hardcodedcatalogsize or broad either-count allowance. Testonlybaseline passes withoutnewskills andwithfuturecatalogs. Freshworkersbeginbeforeexactrestore; no production/skillchangesornewsemanticrerununlesshashchanges. No cap/dependency/gatechange, all14FR/sevenSCassigned, Jevnotconfigured; graphcheck/MEMHYbeforeprepare.

T027 verified2b852945/integrated2b407d77, 3795passed/3optionallegacy skips228.19s, judge0.99. A10 resolved; strict catalog consumer now follows rendered count. Restore exact approved skill snapshots next; all14FR/sevenSC remain assigned, no unassignedcritical/highfinding.

## Catalog rendering and restore-mode correction

Wave25 strict fullgates stopped bothskills after1084passed on own-tree AGENTS generated-list drift and package permission mismatch. Agent atomic mkstemp restores created0600 sourcefiles; actualwheelinstall normalizes0644 and strict snapshot correctly refused. Approved archives themselves are0644. Archivewave, preservefailedattempts/logs; serial T017premium then T018mid, eachexplicitlyownsAGENTS GENERATEDBLOCKONLY and restores every approved source/test as0644 beforefocused/fullverify. Use context.agents_block/replace_block through Transaction withnormalpaths/config resolution and preserve maintainerprefix/suffix exactly. No sourcewording/test/gate weakening; T019 stillownsfinaldocs. All14FR/sevenSC assigned; no unassignedcritical/highfinding/cap/dependencychange.

T01755e37d97 integratedf97a5709/tick54ac2518; third overallfull3805passed/3optionallegacy skips225.61s, final114focused includingoffline/dogfood. Semanticapprove0.95, exactsource/modes/catalogapprove1.0; landedhashesconfirmed. Next T018serial.

T018980d3b16 integrated1b263303/tick72c39710, secondoverallfull3816passed/3optionallegacy skips266.18s; final121focused incloffline/dogfood. Semanticapprove0.94 + exactsource/modes/catalogapprove1.0; landedhashesconfirmed. A11 resolved. NextT019mid/T020premium parallel, bothjudged. Coreunchanged18309.

## Cold installed preview regression and T028

T019b72a3574 integrated30b4c376/tickd442a148, full3816passed/3optionallegacy skips245.34s,158focused, judge0.94. A9resolved. Safe reviewed recipe refreshedonly10ignoredrootagent surfaces+.sync; AGENTS unchanged, no registry/setup/hydration.

T020 actualinstalled first--plan added_virtualenv.pyc/parentdirectory twice,280otherentries unchanged. Separate independent freshvenv .pth/watchdog proof confirmedproc.run watchdog-I ignores PYTHONDONTWRITEBYTECODE and startswithout-B. AddT028 ownsproc.py andunit/CLI regressions: add-B withoutlifecyclechange, proveactualcoldhook andfullcoldinstalledruntimepreservation, keepallwatchdog/signal/timeoutcontrols. T020 dependenciesincludeT028, diagnosticdraft frozena02d66c9 with3actualscenarios passed usingEXPLICITtemporarywarmup, notSC002success/fullverify; remove warmupin freshretry afterT028. Wave28 mergedT019only, T020abandonedbeforeverify andarchived. No cap/dependency/gatechange; all14FR/sevenSCassigned, graph/MEMHYrequired beforeprepare.

T028d243436b integrated201d70ab/ticka5f7dbb4, firstfull3818passed/3optionallegacy skips268.74s;65focused148.26s, actualredbefore/greenaftercoldvenv+installedCLI, landedjudge0.99. A12resolved. FreshT020 restorediagnosticcandidate afterbegin, removeallwarmup, addpreliminaryjudged machineconfig/allselectedAGENTSexterior/actionsettingsaccounting/skillbytes/runtime-share-shimrollback assertions withindeclaredtestscope. No source/gate/capchange.

T0201489ad22 integrated4ffaeafd/tickb778e2b6, firstfull3821passed/3optionallegacy skips483.17s;3freshactualcoldscenarios passed with0skips, judge0.95. Allpreliminarytestreviewcorrections resolved. No warmup/cacheexclusion; exactpreexistingmachinebytes plusonlyrequestednewtargetcacheartifacts, wholectoldruntime nopyc, action/settings/skillbytes/privatepolicy/metadata/index/ops/provenrestoration checks pass. Finalcombinedstageverificationnext.
