# Hygiene batch acceptance record

Branch: `feat/hygiene-batch`. Original base: `a040bfd`. All 20 tasks passed independent task review. Final whole-branch review, its scoped fix rereview, test-only acceptance addendum and renewed final acceptance passed. See [the release-readiness assessment](../../notes.md) for remaining packaging/publication gates. No branch push, merge, release publication or GitHub issue mutation was performed.

Only Claude, Codex and Goose are supported project targets. Remote MCP retains Claude Code and Claude Desktop as separate target IDs. Unsupported generated surfaces are retired with preservation guards; historical fixtures retain their original inputs.

## Group gates

Every CI row below has only the explicitly permitted local DK048 test failure (`tests/test_doctor.py::test_a_venv_behind_the_declared_dependencies_is_reported`). Six existing warnings exercise deprecated dotted command spellings. The counts are not a claim of an entirely failure-free local suite.

| Group | Accepted product | Passed | Skipped | Seconds | Installed-wheel acceptance |
|---|---|---:|---:|---:|---|
| 1 | `ab7eeff` | 4,860 | 53 | 414.12 | Passed, zero network |
| 2 | `7f5a392` | 5,623 | 58 | 456.45 | Passed, zero network |
| 3 | `831c009` | 5,748 | 58 | 463.82 | Standalone, central runtime, historical upgrades and pin gates passed |
| 4 | `94e08db` | 5,809 | 59 | 495.92 | Standalone/trust, central runtime, historical upgrades and real release build passed |
| 5 | `d024b9a` | 5,931 | 59 | 511.53 | Four gates passed, including 16 immutable legacy behavior cases |
| 6 | `dba8596` | 5,971 | 59 | 477.47 | Four gates passed; Python 3.11.14 standalone also passed |

## Group 6 candidate verification

At `dba85965d2a29ff41b45ce4e549da3853be5700a`, a real offline wheel/sdist release build passed. Installed provenance is packaged-build, exact SHA, clean. Every release inventory hash and SHA256SUMS entry matches. Installed command digest matches the built release: `57357bbcd388dea7014cb1f829670c5a42041e0a68d232567072ea533cab2098`.

The local runner image `dkify-hygiene:dba8596` built successfully from the sealed clean context. Its build verifies the installed wheel, depot wheel, source pin, read-only trusted command digest and child environment. Image manifest: `sha256:f42cc952e3038ca91cbc3ec359eab7ad985b897037c004e928000381dad681bc`. This resolves the earlier inability to exercise Docker; no image was published.

Installed-wheel standalone, central-runtime, three-version historical upgrades (pristine and edited), and immutable legacy behavior checks all pass with zero network attempts. The Python 3.11.14 standalone run also passes with zero network attempts; its first attempt lacked the verifier-only pytest dependency, which was installed offline before the passing run. Python 3.11 syntax parsing passed all 131 changed runtime/build files. Primary host CI uses Python 3.14; the actual Linux runner image uses Python 3.12.

The three execution contracts remain byte-identical:

| File | SHA256 |
|---|---|
| `schemas/dk.execution.v2.json` | `152c358de6215b679440c6c861629b8f98230353c5f2db32a4bf63b2ee2d9780` |
| `schemas/dk.run.sync.v2.json` | `22e717b7c93a5dde73fd169ee3956f4e15ef70acfef3755e48b4c3214fc789ae` |
| `schemas/dk.routing.v1.json` | `b937a5ec5f432a3b0d831a026463d8a80e57ca877dd5c963bce33bbe6766458c` |

Fresh dev scaffolds have 100 files with distributor on and 97 off, down from 273 and 142. The rc1 fixture drops from 402 to 146 files. CHECK is pure and real upgrades converge in the historical gates. Live dogfood reports Up to date; its last required migration (`e48b85e`) only added replacement markers and preserved all ten recorded behavior fingerprints. The pre-existing mesh finding remains (DK055 at the time; DK040 on 2026-09-27); no credentials were changed. The owner's four intentional deletions and unrelated DK-OS plan remain untouched and unstaged.

## Limits and deferred work

Task 1's measured serial improvement is 3.9% (552.75s to 531.05s), short of the requested 40%. Correctness was retained and the shortfall was explicitly accepted as a recorded ruling; this record does not claim the performance target was achieved.

The backlog proposal contains three edits and 28 no-ops over 31 issues; it proposes zero closures and zero backlog reduction. No issue operation is authorized by this record. Recompare live metadata and obtain separate authorization before applying the exact proposed edits.

Final broad review completed, followed by one combined fix wave and one scoped rereview. The three nonblocking follow-ups below remain explicitly deferred.

## Final fix acceptance

Final reviewed runtime/scaffold candidate: `457421722a415682a9673d57347358be0b9b9213`. Offline wheel/sdist construction, all artifact hashes, SHA256SUMS and installed provenance passed. Installed command digest: `26e387d9e3be27b63e146eb72552a8755a71f5db2cc49e9119c7718dbd26d094`. All four wheel gates and Python 3.11.14 standalone passed with zero network attempts. Frozen contracts are unchanged. Actual image `dkify-hygiene:4574217` passed its build checks; manifest `sha256:dc35f32aaf9dfff2989452e4924c4c1b0ef9185549a53bc622bd1c9da1835de0`.

Initial final CI at that candidate reported 13 failed, 5,970 passed, 59 skipped and six baseline warnings (481.74s). Twelve were stale expectations from the reviewed prose/reporting changes, plus the permitted DK048 failure. Test-only `3bb435d` updates eleven goldens and one obsolete wording assertion. Independent audit verified exactly 60 debug-output hash changes, 2,382 unchanged leaves, no path/config/index/exit/count drift and no weakened behavior assertions. All 27 affected tests passed without capture mode; independent review approved the test-only change. The final CI rerun at `3bb435d26a9fd0507069284a545fc8b0efa64f6e` passed the agreed gate: **5,982 passed, 59 skipped, six baseline warnings and only the permitted DK048 failure**, in **481.59s**. The initial failed run is not an accepted gate. No runtime or build-input changes occur between `4574217` and the later test/scaffold commits, so their exact wheel/image evidence remains applicable to the product behavior without relabeling artifact provenance.

Final dogfood commit `e93046e` contains only the four regenerated debug surfaces and their manifest hashes. All ten pre/post behavior fingerprints match; `upgrade --check` exits 0 and reports Up to date. Doctor reports no DK054. The pre-existing mesh finding (DK040 on 2026-09-27), unset OpenRouter key warning and stale dependency graph warning remain operational findings, not a clean doctor claim. Owner deletions and the unrelated DK-OS plan are untouched.

## Final review scope disposition

The whole-branch review covered `a040bfd..f75095f`. It found one Important pin/recovery interaction and five bounded Minor fixes. The single fix wave was committed as product `0f0cd6d` plus scaffold-only gate `4574217`. Independent scoped rereview of `f75095f..4574217` judged all six findings ADDRESSED, with spec and quality PASS and no new breakage. Frozen regression replay failed 11 tests against the old code (64 passed), then passed all 75 against the fixes; 107 adjacent tests also passed.

| Finding | Accepted fix |
|---|---|
| I1: root `--no-refresh` hid pin recovery/help exemptions | Parse root options before command discovery; preserve ordinary pin refusal and secret-safe remedies. |
| M1: debug seed could skip introspection | Fresh/template configs explicitly continue through introspection and confirmation. |
| M2: duplicate distributor gate run | One recursive `pytest tests` invocation includes `tests/dkd`. |
| M3: CHECK claimed a completed backup | Preview says “would back up”; apply reports the completed action. |
| M4: obsolete vendored-price fallback documentation | Describe actual environment/config/default selected-source policy. |
| M5: replacement migration counted as addition/reduction | Report explicit replacement and deduplicated update counts; CHECK stays pure. |

Three nonblocking follow-ups remain explicitly deferred: the full changed-contribution and null-seed delete/off-on/re-init sequence; exposing the pristine proof category on command-migration actions; and an actual final worker/child-loop regression reading the physical index. Existing focused tests and source inspection support the implemented boundaries, but do not establish those additional cases.

The controller accepts the review's eight stated scope limits:

| Review declined to judge | Controller disposition |
|---|---|
| Completion of research kits 009–012 | Not part of this hygiene batch; no implementation claim. |
| Forced deletion of remote `harnesses.py` | Superseded by approved amendment 7 and recorded contract-preservation ruling. |
| Removal of all wrappers/direct-child ordinary imports | Approved compatibility and runtime identity boundaries remain intentional. |
| Restoration of unscoped rollback | Contrary to the recorded controlled-refusal decision; no reset/clean restoration. |
| Further optimization to reach 40% | Accepted measured shortfall remains disclosed; no new performance scope. |
| PR publication, merge, release, Carbon deployment or issue mutations | Outside authorized local delivery; none performed. |
| Restoration of owner deletions or incorporation of DK-OS plan | Unrelated owner work remains untouched and unstaged. |
| Exhaustive filesystem/platform/provider combinations | No exhaustive claim; evidence is the named tests, inspected boundaries and recorded gates. |

## Chronological rulings

The following preserves every controller ruling and its stated cost from the execution ledger, including later refinements. It is a durable decision record, not an assertion that a hypothetical cost occurred.

1. Ruling: work in the approved feature branch in this single checkout — user requested this branch and there is no second session using the tree — cost if wrong: relocation before concurrent work.

2. Ruling: six groups are local verification boundaries, not automatic pushes or merges — user approved implementation only — cost if wrong: publication happens in a later step.

3. Task 1 Ruling: allow committing the correctness-verified fixture change before the paired performance run finishes, so read-only review can overlap the long benchmark — no task completion until timing evidence is recorded — cost if wrong: a review fix may require another after measurement.

4. Task 1 review: code/spec approved, conditional on paired timing and scoped PTY evidence. Ruling: accept 913 KB historical archive — 400 KB was an approximate size estimate and all required exclusions are verified — cost if wrong: a small repository size increase.

5. Task 1 Ruling: retain reviewed simple cache and record unmet40% target — bounded profile measured template hash0.0224s, copy+Git0.054s, fresh init0.1312s; even eliminating fresh init from all821tests would save~108s versus221s needed, and many tests do not initialize — cost if wrong: later performance work may improve the3.9% gain; no assertion/coverage weakening is justified. Final report must disclose target shortfall.

6. Task3 Ruling: detect_stack precedes interactive_walk in INIT_STEPS — existing detected gates feed interactive defaults, so the illustrative table was reversed and behavior preservation governs — cost if wrong: revisit table ordering, with golden/interactive tests exposing drift. Plan and brief corrected; no no-op facade step.

7. Task3 Ruling: preserve original manifest entries in group1; retain explicit compatibility writers for currently unmanifested generic copies untilTask5 — adding them to shared plan makes initialmanifest record new entries, conflicting with literal golden parity and Task5 ownership of manifest expansion — cost if wrong: small temporary writer duplication, removed when Task5 adds inventory. Avoid artificial hidden-manifest artifact flags.

8. Task3 Ruling refinement: defer unused build_core_plan plane/mesh parameters untilTask5 implements actual feature gating/Plane inventory — no-op API placeholders imply unsupported behavior — cost if wrong: Task5 adds two parameters at the point of use.

9. Support-scope Ruling: apply three-product support to remote MCP catalog inTask16 too, retaining Claude Code/Desktop, Codex andGoose — user said onlytheseproductsgoingforward; Desktop is Claude family, notanotherexecutiontarget — cost if wrong: easycatalogadjustment; no user-level clientconfig is mutated.

10. Task5 Ruling: split expandedTask5 into5A targetcontraction/retirement,5B originalscaffoldprune,5C manifestownership/mergewriters, sequentialandindividuallyreviewed withinunchangedPR2 boundary — owner three-target expansion plus actualinventory reveals several independent preservation boundaries — cost if wrong: extra localcommits/reviews, no extra productbehavior. Task5 onlycompleteafterallthree; group2stillgatedafterTask6.

11. Task5A Ruling: config-less adoption seeds the valid fresh-init default Claude instead of invalid ai:[default], retaining first-adopt minimal config+manifest and subsequent manifest-only behavior — contraction exposes invalid sentinel and there is no existing agent choice to override — cost if wrong: config-less legacy project receives a different explicit default and can select another supported target; existing all-retired configs still require operator selection. Tests cover both adopted legacy configurations.

12. Task5C Ruling: reuse nullable seedhash and existing contrib: namespace for ownership evidence, with sharedsafe recording acrossrefresh/init/pack/extras — inventory is not origin, extra provenanceflags would remainunsafe to olderreaders ifrawobservedhashes persisted — cost ifwrong: conservative retention or additional explicitprovenanceformat maybenecessarylater; no genericcontributorledger now. Preflight task-5c-provenance-design.md complete, concreteco-ownedJSONbug routedimmediate5Afix.

13. Task5B Ruling: retire disabledPlane example/lifecycle rawcopyassets with exactpathhashes frompinnedrelease sourceblobs becauseplane-offconsumerfixtures lackthem;5Cowns enabledassetmanifestinventory — off-featurepruning mustcoveron→offtransition — costifwrong: missinghistoricalhashleavesconservativeleftover, unknown/editedbytesneverdeleted. No vendoredPlanetree scopeexpansion. Implementerreported169scopedpass plus72Jev/doctorpass1knownexcluded; finalreportpending.

14. Tasks 13–15 Ruling: explicit dk.layered.v1 sparse marker plus document-level inherit:none fallback; unmarked files retain legacy semantics — omissions and order are otherwise ambiguous — cost if wrong: more format documentation and some larger retained files.

15. Tasks 13–15 Ruling: only independently pristine seeds may transfer defaults ownership after current semantic equivalence; edited/unknown explicit choices stay explicit — equal bytes alone do not prove user intent — cost if wrong: less footprint reduction and more replacement-mode files.

16. Tasks 13–15 Ruling: packaged < identity-bound cache < machine < project < supported environment/flags, with identities resolved before cache — prevent cross-project alias contamination and preserve overrides — cost if wrong: cache freshness may be hidden by intentional higher-layer values.

17. Tasks 13–15 Ruling: external or symlink custom prices files remain read-only legacy sources; migrate only contained owned regular files — project upgrade must not mutate external configuration — cost if wrong: those projects retain full config until explicitly relocated or edited.

18. Task 17 Ruling: retain behavior adapters and distinct scheduling orchestration; definition-name scans allow justified wrappers — the preflight disproved equivalence of several named pairs — cost if wrong: some duplicate-looking entry points remain, but no weakened public contracts.

19. Task 17 Ruling: deprecated unused dkify rollback_to keeps its signature/None no-op but refuses unscoped non-None cleanup, rather than porting reset/clean into shared code — local call search found no production users and prior lessons document actual data loss — cost if wrong: external importers receive an actionable failure instead of unsafe legacy cleanup.

20. Task 17 Ruling: preserve each run-ID format and exception/return contract through thin adapters; share union redaction and strongest atomic durability — removing names is subordinate to correctness — cost if wrong: consolidation is smaller than the illustrative plan assumed.

21. Task 5C Ruling: allow an explicitly declared transform on present seeded artifacts for the existing additive model-alias behavior — routes the late writer through CHECK/apply without reclassifying models or changing defaults — cost if wrong: one optional Artifact seam needs maintenance; tombstoned files remain absent and Task 14 later stops inherited-alias materialization.

22. Task 5C Ruling: blocked required shared setup produces controlled nonzero init/pack outcome after successful receipts/config are recorded, with named repair/retry guidance — silent partial setup is misleading and destructive rollback would risk user files — cost if wrong: callers formerly accepting partial setup must now handle the failure and repair it.

23. Task 6 Ruling: controller updates only the dogfood gate test path in a separate configuration commit — the moved suite must remain runnable by this repository gate — cost if wrong: one local configuration line needs reverting; no agent/version state changes. YAML writer validated semantics but collapsed folded layout; retained original layout after parsed semantic equality check.

24. Group2 integration Ruling: interactive configure yes to install a missing CI workflow explicitly restores it, while automatic init/upgrade preserve seed deletions — honoring an explicit installation request requires distinguishing it from background reconciliation — cost if wrong: one explicit intent option remains in the shared installer. Existing files must remain untouched. Resolve deferred5C configure refusal catch at this same boundary with controlled named diagnostics; no general output refactor.

25. Task7 Ruling: mismatch remedy replays only known catalog command words, not arbitrary argv — positional/options values may contain secrets, and the diagnostic can reach hooks/MCP logs — cost if wrong: users must reenter their own options instead of pasting an exact full-command retry. This supersedes the illustrative same-argv remedy.

26. Task7 Ruling: blocked required migration returns controlled incomplete/nonzero while preserving safelycompleted changes and the old pin — success cannot imply compatible migrated state when required vendor work failed — cost if wrong: callers previously accepting partial upgrades must handle refusal and retry. Safe userorphan retention alone is not a requiredmigrationfailure.

27. Task20 Ruling: preserve #245's unimplemented project branch-default requirement rather than close it as fixed by339 — merged PR339 explicitly says only2of3asks delivered, source feature_branch search empty — cost if wrong: one issue stays open until final code evidence justifies closure, proposed reduction may be below14.

28. Task8 Ruling: preserve an unexpected physical central runtime directory and refuse rebuild with move-aside guidance — no released version shipped this layout, and renaming an active venv breaks embedded interpreter paths — cost if wrong: operator must explicitly relocate or retire the unexpected installation. Atomic symlink generations remain the normal path.

29. Task10/11 Ruling: Task10 owns explicit command-bodies-v1 manifest completion and fresh-init wheel-backed surfaces without corebodycopies; Task11 owns existing-project preservation/removal and completion publication — freshwheeldefault and legacycompatibility otherwise conflict between task examples — cost if wrong: small manifest/fresh-scaffold plumbing moves one task earlier; existing projects keep legacy provenance until safe migration.

30. Group3 Ruling: pin validation uses registered raw configuration access and validates syntax/mapping/version without blocking existing supported legacy ai repair — schema-wide validation before configrepair traps valid historicalusers — cost if wrong: non-pin schema errors are deferred to owning command/check instead of pin guard. MalformedYAML/nonmapping/malformedpin still refuse.

31. Task13 Ruling: effective(name, project_root=None) follows existing config.load current-directory resolution; packaged(name) is the explicit hermetic defaults API — retaining typed resolver semantics avoids a second implicit meaning of absentroot — cost if wrong: illustrative callers treatingNone aspackaged-only must usepackaged(), documented/tested ratherthan silently ignoringproject ormachine state.

32. Task14 Ruling: preservation takes precedence over old upgrade roster expansion for existing projects, including omitted lanes and retained provider requirements — refreshing first destroys the pre-migration choices that Tasks13–14 must preserve — cost if wrong: old projects may need an explicit model/provider configuration change to adopt newer defaults. Lane renames/transplants still preserve existing resolutions; fresh seeds inherit current defaults.

33. Task15 Ruling: publish one atomic snapshot.json containing catalog data, freshness and ETag rather than separate prices/models/meta files — a single publication prevents fresh metadata describing mixed generations, and this cache format is new — cost if wrong: tools expecting the illustrative per-name YAML paths must use the documented snapshot/projection interface. Provenance names actual snapshot.

34. Task15 Ruling: no-refresh flags/env/config disable automatic and optional cache refresh, including sync-models optional cache phase; explicit drift catalog fetch and sync provider probes retain their deliberate network semantics — refresh controls are not a new global network ban — cost if wrong: an operator wanting a total offline mode must avoid explicit network commands; documentation/tests must make this distinction clear.

35. Task16 Ruling: retain harnesses.py for remote MCP target rendering while contracting catalog to claude-code/claude-desktop/codex/goose — project scaffold adapters have different transport, credential, global-path and output contracts, and approved amendment7 permits deferred retirement — cost if wrong: the remote adapter module remains until an equivalent shared interface is designed; unsupported targets are still removed now.

36. Task17 Ruling: centralize host private packaged-module loading in dkd_loader, while the selected isolated runtime child retains ordinary installed dkd imports — its provider graph uses package-relative identity and dependencies, unlike host lightweight helpers; merging those boundaries would require an unrelated graph rewrite or mixed class identities — cost if wrong: direct child imports remain a documented runtime boundary rather than using the host private loader; central interpreter/provenance and installed-wheel gates remain required.

37. Task18 Ruling: formalize unspecified compatibility-removal deadlines at4.0.0 alongside explicit pack-add4.0, with since3.0.0rc1 meaning registry announcement rather than claiming historical introduction — preserves a full major-version migration window without premature removal; no existing source deadline found — cost if wrong: compatibility remains longer and #443 proposal timing must align with this declared schedule or be explicitly revised later.

38. Task20 Ruling: retain all11 proposed duplicate-source issues independently and propose zero closures — issue bodies contain distinct acceptance requirements, while245/319/386 stillhaveunresolvedasks; forcing umbrella merges would obscure ownership rather than prove duplication — cost if wrong: backlogcountdoesnotdecrease and laterowners mayconsolidate with explicitrequirementtransfer. Exactnarrowedits245/246/443 plus28explicitnoops remainreviewable; noGitHubmutations.

39. Final acceptance Ruling: complete test-fixture synchronization for the already reviewed M1/M5 edits after the scoped review, with no second product fix wave — required CI exposed 11 stale generated-output goldens and one obsolete reporting assertion omitted from focused coverage; accepting them as failures would violate the binding CI gate — cost if wrong: extra scoped validation and a risk of blessing unintended bytes, mitigated by an exact changed-path/hash audit and independent test-only review. No production changes authorized by this correction.
