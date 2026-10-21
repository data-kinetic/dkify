# Implementation seams and proof boundaries

Nick approved exactly 2,000 additional core lines (cap 17,350), local stage closure, and the existing design. Keep source readable and reuse existing APIs; do not compress statements or hide runtime Python in scripts/data to evade the cap. No new dependency, real upgrade, provider execution or push is authorized.

## Discovery and target preview

T006 provides schema-conforming installed/target receipts and a pinned staged checkout for later planning. Keep discovery functions independent of CLI registration until T008. Use trusted dkify upstream, never a consumer app's origin. Full commit IDs and consistent source receipts are required; null/contradictory evidence stays manual. An existing `_build.json` is not the only valid evidence: a noneditable PEP 610 Git commit agreeing with uv's requirement receipt can identify older uv-managed installations. Verify tool/entrypoint paths and refuse contradictions.

The direct-URL standard defines immutable VCS commit identity and editable-directory metadata; this permits a provenance fallback, not trust in an arbitrary URL. [PyPA direct URL specification](https://packaging.python.org/en/latest/specifications/direct-url-data-structure/).

T007 runs the candidate's versioned pure preview API in an isolated process with project event logging disabled. It must use that candidate's config/render/ownership semantics. Do not render new templates with old code and call the result the approved target plan. A target without the protocol can be checked, but apply is unsupported. Preview must neither hydrate missing entry caches nor run project gates; add an explicit no-hydration path to the target scaffolder/renderer and report missing inputs. Honor override layers, server locks and the main-checkout-owned read-only DK-OS connection.

T005 exposes typed doctor collection without printing or logging; retain run() as the compatible human/NDJSON adapter. Pure preview can omit the existing hydration-capable sync leg and use T007's pure assessment instead. Stable codes must be explicit, never slugified from prose. Preserve existing warning/error counts and exit behavior, including manual trust evidence.

## Actual recovery and stable helper

Read-only metadata inspection found the old real installation is uv-managed dkify 3.10.0 / Python 3.12 with PyYAML 6.0.3, no build stamp, but agreeing trusted Git receipts. Its native PyYAML artifact requires the recorded old interpreter/ABI. Do not assume the new candidate's interpreter can reconstruct it.

T011 may retain verified installed distributions as private recovery wheels using their installed WHEEL/METADATA/entry points/RECORD: preserve native extension and compatibility tags, verify source RECORD hashes, omit generated outside-site-packages launchers and installer-only metadata, and recompute wheel RECORD. uv regenerates the console entrypoint. These are private recovery inputs, never published artifacts. The formats and hash requirements are defined by [PyPA wheel format](https://packaging.python.org/en/latest/specifications/binary-distribution-format/) and [installed-project records](https://packaging.python.org/en/latest/specifications/recording-installed-packages/).

Prove old-tool/dependency reconstruction in separate uv tool/bin roots with empty cache, offline/no-index mode, exact old base Python and downloads disabled. Snapshot a stable helper package containing bootstrap, proc and emit plus minimal __init__, launch with the resolved base interpreter outside the replaced tool and isolated Python mode. Explicitly insert only the helper's private absolute root. proc imports emit, so copying only proc is insufficient. Hash the snapshot; no later imports may resolve to the replaced package.

Synthetic helper-boundary tests from T002 are not proof of actual dkify recovery or interruption inside uv. Test actual distributions, failed/partially absent tool state, and a controlled live uv interruption before enabling the corresponding support claim. Missing provenance/artifacts/interpreter or failed proofs blocks automatic activation. Do not weaken that gate to finish a stage.

## Pure preview operational details

T021 binds staged Git metadata as well as source bytes; cached source must never run Git and candidate imports must use Python -B to avoid bytecode writes changing that receipt. Run the target versioned API using isolated Python (-I -B) with an explicit pinned source path and controlled cwd, no CLI feedback side effects, and DKIFY_NO_EVENTS=1. Do not use doctor.collect(include_sync=False) unchanged in this pure path: it still executes PATH/shim --version and Git. Reuse Finding or individually safe helpers and report omitted proof. No configured gate/setup/provider runs during assessment.

For dirty assessment, avoid Git status/hash-object filters: a private local probe showed status executes clean filters even with GIT_OPTIONAL_LOCKS=0 and fsmonitor disabled. Read index/tree records (ls-files --stage -z, ls-tree -rz HEAD), compare directly computed blob hashes/modes, and conservatively classify transformed content. Validate relative paths, every ancestor, links and ownership records before any source read.

## Recovery receipt handoff

An isolated uv0.12.6 wheel experiment produced requirement `{name="dkify",path="/private/.../dkify-X-py3-none-any.whl"}` and direct_url `{url:"file:///private/.../dkify-X-py3-none-any.whl",archive_info:{}}`, without Git identity or archive hash. A preserved build stamp alone is insufficient. T009 adds actual source repository identity (custom DKIFY_SOURCE/custom upstream must not be mislabeled trusted). T011 retains the already validated old receipt bound to recovery wheel digest and installed snapshot in private evidence. T012, which owns upgrade.py, must recognize only matching canonical wheel/direct URL plus validated retained receipt/snapshot evidence, reject contradictions/tampering/missingmaterial, and preserve existing Git/directory cases. Recovery must remain discoverable as its exact old SHA; no arbitrary wheel URL/filename/stamp can confer provenance.

## Durable writes and locks

Existing runlog.write_json/Transaction writes lack fsync/private creation; Transaction rollback overwrites subsequent edits. T010 implements a small durable private writer in upgrade_bootstrap.py (shared with T011): unique temp, explicitmode, fsyncfile, replace, fsyncparent; private directories0700 andbackupfiles0600. Persistent nonblocking flock files must never be unlinked/replaced. Release only by closing, never LOCK_UN on an inherited shared description. Reuse upgrade.fingerprint/CAS protocol with fresh activity checks; locks serialize cooperating upgraders, not editors.

A private macOS proc.run experiment passed machine-lock FD as stdin parent→helper→synthetic mutator. The mutator retained the lock after parent/helper SIGKILL until watchdog termination at5.04s. This is synthetic, not proof UV retains FD0. If used, argv carries request path, input must remainNone, validate/retainlockFD0, and direct mutators receive it explicitly. Watchdogs do not retain it; uv/descendants redirecting or closing stdin break the chain. T011 must prove actual supported UV behavior and interrupted installation, or use a different verified handoff. Do not claim lock reacquisition proves all descendants dead.

T009 preserves unstamped legacy VERSION-only normal path selection without claiming SHA proof; stamped runtimes failclosed when share receipt missing/malformed/mismatched. Targetpurepreview always uses its packagedshare. Hash share content at publication/planning, notstartup; mutable entrycache and receipt self-hash require explicit separation. Preserve user-edited central content via ownership/manual outcomes in upgrade, while existing explicit setup behavior stays compatible. Installer clones DKIFY_SOURCE committedref; local/customsources must not be labeled trustedGitHub automatically.

## Runtime input binding at T012

T009 artifact_digest binds the stable dkify package; legacy_share_receipt relies on that meaning. T011 retains actual dkify/PyYAML/interpreter reconstruction evidence. T012 must also bind dependency stable bytes/metadata and the retained base interpreter into the reviewed plan/current receipt (for example canonical receipt evidence or explicit known runtime inputs), and recheck them beforeactivation. Fresh preparation alone cannot waive changes to those inputs afterreview. Preserve package-digest semantics forlegacyshareproof, ignorevolatilebytecode onlyinexplicitinstalled/sharecontexts, and neverexclude candidatecachebytecode fromstrictsourcehash.

## Byte-exact old package and usable recovery

Repack old package bytes/modes unchanged, including absence of_build.json. Adding a stamp to the recovered old package changes its approved package digest and invalidates legacy proof. Retained external source receipt, private wheel digest and installed snapshot prove oldSHA; an old --version may correctly stillomitSHA. Candidate preparation uses a separate private copy beforeadding its reserved source stamp/buildingwheel, leaving reviewedcacheunchanged. Retain and print the direct stable base-Python helper command beforeactivation: restoredoldCLI or failedtoolenv maynotprovide upgrade --resume.

Journal fileprimitive assumes parent directories already exist; T013 must prepare safe generated parents and explain/reconcile any incidental emptydirectories, ratherthanassuming atomicfilewrite creates them. Runtime/manual/directory publication isnotanordinary Journal.apply_file operation.

## T011 evidence and T012 continuation

T011 is verified; see verification/T011.md for the exact measured platform/version boundary. Its prepare_recovery/prepare_candidate APIs retain validated private distributions and source receipts, helper_command/recovery_request produce the direct stable runtime route, and retained_source verifies old or candidate private-wheel provenance. Actual interruption proof includes both retained base interpreters. Whole-environment and external-launcher conflicts refuse overwrite; unknown platform variants remain manual.

T012 must not continue lazy imports from the replaced environment. It must use a complete retained controller and native dependency snapshot outside that environment, or a verified target continuation capability. Pure preview v1 alone does not prove target CLI resume support. Runtime operations in the minimal bootstrap do not migrate selected projects or publish machine share/shim. Those need explicit fixed, reviewed actions and recovery ordering in T012, followed by T013–T015 project implementation. Old-runtime restoration must respect any project format dependencies. No completed CLI orchestration is implied by the T011 runtime proof.
