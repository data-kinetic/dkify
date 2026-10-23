# Lessons

What went wrong, why, and what to do instead. Read before work that resembles something already attempted. Keep it under ~200 lines: merge duplicates, drop lessons the code now enforces.

## L-20261021-private-runtime-modes — protect parents while retaining package modes
**What happened**: PR 828's Linux recovery proof first refused shared-runner executable ancestry, then refused package directory differences after CI sync used umask077 (runs39682136410 and39683083620). Feature823 T036 later leaked its private-journal umask077 into verifier children, causing two real mode-control failures.
**Why**: Private parent ownership and exact installed package modes are separate requirements; a restrictive install mask changed the source image the installer had to reconstruct.
**Do instead**: Create a job-owned0700 runtime root outside shared writable ancestry, copy the pinned tool there, and install dependencies with their normal022 mask. Set private journal modes explicitly and preserve the inherited mask for verifier/install children; bind an actual child-file mode probe before verification. Keep exact byte/mode checks strict and prove real offline reconstruction before the full matrix.

<!-- ## <short title> (YYYY-MM-DD)
**What happened**: …
**Why**: …
**Do instead**: … -->

## L-20261018-no-tracked-writes-mid-swarm — write nothing tracked between swarm prepare and merge (2026-10-18)
**What happened**: 005's lead wrote `memory/build.json` after `swarm prepare` had stashed the tree; at `swarm merge` the stash could not be restored over the newer file and stayed in `git stash list` (it was older; dropped by hand after comparing).
**Why**: prepare stashes uncommitted work (tracked and untracked) and merge re-applies it; any tracked write in between conflicts with that stash. The stash also hides untracked brief files from workers while the wave runs.
**Do instead**: checkpoint before `swarm prepare` or after `swarm merge`, never between; give workers copies of untracked references (a scratch path), not the repo path.

## L-20261021-swarm-scratch-fixture-links — archived run scratch can lose symlink identity
**What happened**: T023 found that a captured legacy environment from T011 had regular copies in place of Python symlinks after swarm mirroring, causing a false recovery ownership failure.
**Why**: swarm.mirror copies every child run directory using copytree with its default link dereferencing, including scratch inputs that are not attempt records.
**Do instead**: Preserve captured input manifests; remove copied scratch fixtures after verification and before swarm report/merge, retaining compact proof and gate logs. Repair private fixture copies from their manifest, never the real installation.
**Verification**: Local feedback95d8e5564a46c0bf tracks a future archival link-identity regression; production recovery checks stayed strict.


## L-20261021-review-log-headings — name appended reports by stage (2026-10-21)
**What happened**: T013's full gate rejected duplicate H2 headings after the lead appended a second raw report review to the feature changelog.
**Why**: Each report begins with the same feature heading; the own-tree MEMHY regression checks repeated H1/H2 headings even when no tag is active in this checkout.
**Do instead**: Give each recorded report a stage-specific heading, preserve its evidence, and run the focused own-tree memory-hygiene test after checkpoint-doc changes before preparing the next wave.
**Verification**: T013 attempt evidence is retained; the unchanged approved migration source will retry after the baseline documentation correction.


## L-20261021-partial-installer-images — an environment marker does not prove completed files (2026-10-21)
**What happened**: Parallel live-uv interruption tests stopped after pyvenv.cfg appeared and left an existing zero-byte _virtualenv.pth; strict recovery refused its unproven bytes.
**Why**: Environment creation writes multiple files; a marker can coexist with another file between create and write. An isolated pass does not disprove the retained failure.
**Do instead**: Keep production image checks strict. Distinguish measured image-compatible interruption proof from unrecognized partial-write refusal, and retain actual live-process/lock/watchdog evidence for both supported claims.


## L-20261021-completion-consumers — include completion-state consumers in task scope (2026-10-21)
**What happened**: T014 correctly changed known settings from deferred to verified, but a CLI integration test still required partial/exit1 and was outside the task row. Full verification stopped and ownership had to be replanned before retry. Feature823 T013 later assumed internal sync exit1 while the public legacy-layout CLI correctly refused with exit2.
**Why**: Focused config tests covered the new classification but omitted the public workflow consuming its completion state.
**Do instead**: Declare affected CLI integration tests before dispatch when changing completion semantics. Require strict complete controls plus explicit unknown/manual controls, rather than accepting either result. Derive acceptance expectations from the public command entrypoint before using internal helper outcomes.

## L-20261021-skill-catalog-and-modes — skill additions own generated catalog and file modes (2026-10-21)
**What happened**: Two approved skill sources failed full verification because their tracked AGENTS catalog was stale and atomic snapshot restoration used mkstemp mode0600 instead of source0644.
**Why**: Hash-only proof missed modes, and parallel rows omitted their shared generated command list. Strict offline reconstruction detected installed-mode differences.
**Do instead**: Include AGENTS generated-block ownership in each skill task, serialize on it, preserve maintainer text, and confirm source bytes plus explicit0644 modes before focused/full verification.

## L-20261022-lane-resource-policy — compare effective gate resources before dispatch
**What happened**: Feature823 T002 timed out at600s on one worker in run20261022T151945-1c0f2d; unchanged code passed3865 tests in468s in run20261022T153555-aca701 after resource alignment.
**Why**: The lane did not inherit the lead checkout’s existing local worker-budget/cap settings and competed under packaged defaults.
**Do instead**: Compare effective gates and resource budgets before dispatch; carry only the established project resource policy into the ignored lane config, preserving commands, timeouts and assertions. Retry an environmental timeout only after a concrete environment change; retain failed evidence.
**Verification**: Effective-config equality is mechanically checkable in future swarm setup; no new tag or gate exception is introduced here.

## L-20261022-private-review-projections — private mapping keys are data too
**What happened**: T004 review printed private ref mapping keys; T009 later printed old internal onboarding prose containing private path/host/ref context while locating references. No credential was observed in T009; neither incident is erased by green checks. T013 also printed a synthetic fixture temporary pathname; no real-project or credential data was observed in that incident. T024 later printed an existing internal runner-label comment during review; no credential was observed and the current-source exposure hold remains. On 2026-10-23, T018 source inspection printed a synthetic fixture sentinel and two recovery outputs printed private audit routing paths; no configured or discovered credential, repository body or ref value was observed in those outputs.
**Why**: Generic mapping-key introspection treated private identifiers as harmless structure.
**Do instead**: Treat original maintained docs as restricted until checked, and never print removed bodies or ordinary deletion diffs. Use fixed-key allowlists, silent byte/mode/identity assertions and safe totals; inspect only added sanitized projections after targeted checks. Never dump private keys, raw exceptions or routing values. Record incidents without repeating values. Supply fixed receipt schemas with new evidence and inspect journals silently; this includes synthetic fixture routes and command arguments. Review existing source with silent fixed predicates; bounded new generic hunks may be inspected with comments removed, never by dumping old source bodies.
**Verification**: Public projections require explicit allowlist review; ad-hoc agent probes remain a manual boundary.

## L-20261022-proof-journals — retain successful verification evidence upfront
**What happened**: Feature823 T034 and T012 repeated green focused build matrices because successful child logs, selected-backend metadata and focused XML were not retained initially.
**Why**: Requested versions and tool transcripts were treated as durable evidence, but an independent review could not bind them to actual successful artifacts and executions.
**Do instead**: From the first focused run, retain command/exit, stdout/stderr, JUnit, actual tool metadata, archive/installed receipt byte-mode identities and candidate hashes in an owned private journal. Preserve exact run attribution for composed proof; remove fixture/cache scratch only after compact evidence is copied. Supply the immutable producer-derived logical-label/file mapping too: T016 recovery needed its17direct/14invocation/3scan roles, not a guessed label multiset. A short task wait inside startup grace does not prove a live verifier; reconnect using fixed markers/process identity and a supported wait beyond that grace before retrying.
**Enforcement**: Manual today; a proposed PROOF_JOURNAL check could require the evidence fields, while matching actual candidate/tool identities still needs review.

## L-20261023-audit-ingestion-bounds — prove the parser and child-process boundary
**What happened**: T018’s initial ingestion controls checked header size after parsing and used per-read socket timeouts. Independent review also found inherited child environments and a relative post-spawn timeout; corrected source passed 17 scaled loopback cases.
**Why**: Function-level equivalence did not prove the parser, environment, authentication and process-boundary behavior used by live acquisition.
**Do instead**: Cap cumulative status/interim/header reads before parser consumption. Use isolated request children, one absolute deadline/auth lineage across redirects and actual trickle/env-injection/origin-return controls; qualify OS creation/teardown latency. Retain old capture limits and failed generations. Stop networking at cutoff, bulk-classify pending scope and distinguish reservations from actual receipts.
**Enforcement**: These private source-bound controls are retained evidence, not a product gate. The proposed PROOF_JOURNAL check could require equivalent control receipts; no tag or gate was added here.
