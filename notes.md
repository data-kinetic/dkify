# Hygiene batch: progress and release-packaging assessment

Assessment date: 2026-09-27. Branch: `feat/hygiene-batch`. Implementation baseline: `a040bfd`.

## Assessment

The approved hygiene implementation is substantially complete: all 20 tasks have been independently reviewed, all six delivery groups passed their local acceptance gates, and the final branch review's one Important and five Minor findings were fixed and accepted in a scoped rereview. Support is now limited to **Claude, Codex and Goose**. Claude Code and Claude Desktop remain separate remote MCP configurations within the Claude family.

**Candidate construction is proven; release certification and publication are not complete.** A clean-source wheel/sdist build, installed-wheel acceptance, historical migrations and an actual runner-image build have passed. That does not establish a certified Carbon/dkify release, a successful Linux release workflow, or an authorized publication.

The final local acceptance checkpoint is complete: CI at `3bb435d` recorded **5,982 passed, 59 skipped, six baseline warnings and only the permitted local DK048 failure**. Dogfood commit `e93046e` regenerated the four reviewed debug surfaces plus their manifest; post-upgrade CHECK is clean. The remaining release gates are version/source selection, release documentation, exact final artifacts, remote release checks and shared certification—not unfinished hygiene code.

The file named in the request, [2026-09-27-hygiene-verification.md](.dk/plans/2026-09-27-hygiene-verification.md), is the acceptance and decision record. The original task requirements and approved amendments are in [2026-09-26-hygiene-batch.md](.dk/plans/2026-09-26-hygiene-batch.md). Both were reviewed against current code, workflows and recorded execution results. Earlier per-task status paragraphs are historical checkpoints; later final evidence takes precedence.

## Progress against the original plan

| Plan area | Current assessment | Remaining qualification |
|---|---|---|
| Task 1: cached pristine scaffold and rc1 fixture | Implemented, reviewed, correctness and isolated-copy checks pass. | **Performance target missed:** measured 552.75s → 531.05s, a 3.9% gain versus the requested 40%. Accepted explicitly; further optimization remains separate work. |
| Tasks 2–4: upgrade/init/doctor tables | Implemented and characterized against prior behavior. Doctor isolates individual check failures and continues. | Six baseline dotted-command deprecation warnings remain. The allowed local DK048 test failure is disclosed, not called a green test. |
| Tasks 5–6: prune scaffold, retire unsupported targets, manifest ownership, move dkd tests/docs | Implemented for the three supported agent families. Pristine retirement, edited-file preservation, seed deletion intent and shared contributions have guards. dkd tests now live under `tests/dkd`. | Full combined contribution-change and null-seed delete/off-on/re-init lifecycle coverage is a nonblocking follow-up. Historical fixtures deliberately retain old agent names. |
| Tasks 7–9: version pin, central packaged dkd runtime, vendor retirement | Implemented and reviewed. Runtime generations have permanent paths, locking and atomic publication. Required migration failures preserve the old pin. | The final root `--no-refresh` interaction was fixed: upgrade, diagnosis and nested help retain exemptions, while ordinary commands still refuse mismatched pins without echoing private arguments. |
| Tasks 10–12: wheel command bodies, project overrides, hosted digest trust | Implemented. Edited legacy bodies become preserved overrides; hosted workers validate image-owned trust. Actual Docker build now passes. | Command-migration actions could expose the specific pristine-proof category for better auditability. A local image build does not replace the workflow's vulnerability scan or hosted staging acceptance. |
| Tasks 13–15: sparse config and bounded catalogue refresh | Implemented with explicit layered/replacement markers, configured price-source preservation, immutable old-reader comparisons and identity-bound cache data. Offline acceptance makes zero network attempts. | Intentional manual catalogue/provider commands retain their network behavior; `--no-refresh` is not a universal network prohibition. Old edited projects may retain larger replacement-mode files. |
| Tasks 16–18: MCP targets, shared helpers, output and deprecations | Implemented. Remote targets are Claude Code/Desktop, Codex and Goose. Shared helpers retain necessary behavior adapters. Removal deadlines are recorded at 4.0. | Remote `harnesses.py`, compatibility wrappers and ordinary imports inside the isolated dkd child remain intentionally; deleting them was not safe equivalence. |
| Task 19: worktree receipt/index projection | Implemented; canonical SQLite rows project into physical JSONL with repeat/conflict/repair coverage. Feature inference reuses the existing resolver. | A real final-worker/child-loop integration test remains a nonblocking follow-up; the final call sites were inspected. |
| Task 20: backlog hygiene | Completed as the approved **proposal-only** deliverable: 31 dispositions, three proposed edits, 28 no-ops. | Zero proposed closures and zero backlog reduction. Distinct issue requirements were preserved. No GitHub mutation was performed. |
| Final review | One broad review, one combined product fix wave and one scoped rereview completed; all six findings addressed. | Subsequent CI exposed stale test expectations. Test-only synchronization was separately audited and reviewed; the final rerun passed the agreed local acceptance gate. |

The original plan should not be described as “every original numerical target achieved.” The 40% speed target was missed, issue-count reduction was superseded by evidence-based proposal-only delivery, and some proposed module deletions were narrowed to preserve contracts. These decisions are explicit in the verification record.

## Verification strength and exact identities

### Completed evidence

- Six group-level CI-form runs passed their acceptance criteria with only the expressly permitted local DK048 failure. Group 6 at `dba8596` recorded **5,971 passed, 59 skipped, six baseline warnings**, in 477.47 seconds.
- Final reviewed product/scaffold candidate: **`457421722a415682a9673d57347358be0b9b9213`**. Product fixes are `0f0cd6d`; the single-run dogfood gate is isolated in scaffold-only `4574217`.
- The final focused regression replay recorded **11 failed / 64 passed** on the prior code, then **75 passed** with fixes. Adjacent coverage passed **107 tests**.
- Four installed-wheel gates passed at `4574217`: standalone execution/scaffold/trust; central dkd runtime; all three historical upgrade versions with pristine and edited cases; and 16 immutable legacy behavior cases. **Each reported zero network attempts.**
- Python **3.11.14** installed-wheel standalone acceptance also passed with zero network attempts. Primary local CI uses Python **3.14**; the runner image uses Python **3.12**. This is not a claim that the full suite ran locally on every supported interpreter.
- Real offline release output exists at `/tmp/dkify-final-release-4574217`. Wheel and sdist build, release inventory hashes, `SHA256SUMS`, installed clean packaged provenance and the installed command digest all passed.
- Final command-body digest: `26e387d9e3be27b63e146eb72552a8755a71f5db2cc49e9119c7718dbd26d094`.
- Local runner image: `dkify-hygiene:4574217`. Verified image manifest: `sha256:dc35f32aaf9dfff2989452e4924c4c1b0ef9185549a53bc622bd1c9da1835de0`. The build checks source identity, installed package, depot wheel, runner pin, trusted command digest and child environment. It was not pushed.
- The three frozen hygiene contracts remain byte-identical: `dk.execution.v2`, `dk.run.sync.v2`, `dk.routing.v1`. Their exact hashes are in the verification record.
- Last measured scaffold counts: distributor on **273 → 100**, off **142 → 97**, rc1 upgraded project **402 → 146**. Final changes alter debug bytes, not scaffold paths; the fixture audit confirms no inventory change.

### Final CI correction

The first full run after the reviewed fixes at `4574217` reported **13 failed, 5,970 passed, 59 skipped, six warnings**, in 481.74 seconds. It is not an accepted final run. Twelve failures were stale expectations: eight init golden snapshots, three upgrade golden snapshots, and one assertion for the superseded “overrides (none)” message. The thirteenth was the allowed DK048 case.

Test-only commit **`3bb435d26a9fd0507069284a545fc8b0efa64f6e`** synchronizes those expectations. A scratch capture was audited before copying: exactly **60 changed hash leaves**, **2,382 unchanged leaves**, and only these four reviewed output paths:

- `.claude/skills/dk-debug/SKILL.md`
- `.codex/skills/dk-debug/SKILL.md`
- `.goose/recipes/dk-debug.yaml`
- `.dk/commands/reference/dk-debug/config.md`

No snapshot normalization, path inventory, config hash, Git-index hash, exit-code expectation or preservation assertion changed. All **27** affected/adjacent tests passed in ordinary noncapture mode. Independent test-only review passed. The wheel/image evidence remains tied to `4574217`; the later commit changes tests only and does not relabel those artifacts as a new source revision.

## Remaining gates to clear release packaging

### 1. Local acceptance checkpoint — completed

The final rerun has no unexpected failures. The four previewed debug documentation updates were applied with this checkout's `.dk/.venv/bin/dkify`, audited and committed separately with their manifest. Post-upgrade CHECK exits 0 and reports Up to date; all ten behavior fingerprints are unchanged. Doctor has no DK054 pin mismatch. It still reports the pre-existing mesh finding (DK055 at the time; doctor reports it as DK040 on 2026-09-27), an unset OpenRouter key and a stale dependency graph. These local operational findings are not cleared by packaging; do not supply credentials or rewrite project state merely to suppress them.

**Exit evidence:** exact CI revision/counts, scoped review outcome, scaffold-only commit, post-upgrade CHECK exit 0, and retained verification record. Do not treat the allowed DK048 exception or pre-existing mesh warning as a clean doctor report.

### 2. Choose a release identity and freeze a clean source revision

Both [pyproject.toml](pyproject.toml) and [src/dkify/__init__.py](src/dkify/__init__.py) still declare **`3.0.0rc1`**; the dogfood pin matches. This work has not selected a new release version or verified whether a proposed remote tag is available.

For another pilot, choose an unused prerelease version after checking existing published artifacts. For stable fleet updates, choose a stable package version and satisfy the shared certification gate; current prerelease identity is not a stable-update target. Keep the Python metadata, exported version, release tag and intended consumer pin coherent. Never overwrite already published versioned artifacts.

Build from a clean checkout of the exact selected commit. The owner working tree deliberately retains four deletions and an unrelated untracked DK-OS plan. In particular, `LICENSE` is deleted locally but remains in committed source; it is included in sdist configuration and the sealed build-input list. The successful clean-clone builds included committed `LICENSE`. They do not validate a package incorporating that deletion. Leave owner work untouched and make any future release-scope change explicit.

**Exit evidence:** an exact reviewed source SHA and consistent intended version/tag, with a clean release checkout. Do not restore or stage owner files merely to make the working tree look clean.

### 3. Rebuild the final distributable set from that selected revision

The current wheel/image are strong implementation evidence, but their source marker is `4574217`. A release selected from a later revision or version needs its own build and exact-artifact verification.

Use [scripts/build-release.py](scripts/build-release.py) to produce the wheel, sdist, `commands-digest.txt`, candidate `release.json` and `SHA256SUMS` into a new empty directory. Install the exact wheel non-editably, with no `PYTHONPATH` source shortcut. Verify packaged provenance, templates, central dkd runtime, historical CHECK purity/convergence and command trust. Retain the acceptance JSON alongside artifacts and checksum the final retained evidence set, as the release workflow does.

Build the runner from the same reviewed source identity using [deploy/dkify/README.md](deploy/dkify/README.md). Its own built wheel and read-only `/opt/dkify/commands-digest.txt` must agree; keep the immutable image digest and source pin with the package evidence.

**Exit evidence:** a reproducible source-to-wheel-to-image identity chain for the actual release candidate, not just a similarly named local package. `release.json` intentionally remains a **candidate**, not a certificate.

### 4. Pass the existing Linux CI and release-specific gates

No new remote workflow execution or current remote status was verified in this assessment. Existing workflows still need to pass on the selected release revision:

| Gate | Repository definition | Why current local evidence is insufficient |
|---|---|---|
| Full test matrix and project integration jobs | [ci.yml](.github/workflows/ci.yml) | Matrix is Python 3.11, 3.13 and 3.14 on Linux; local full CI is macOS/Python 3.14. |
| Full suite against the exact noneditable wheel | [release.yml](.github/workflows/release.yml), [build-runner.yaml](.github/workflows/build-runner.yaml) | Focused installed-wheel acceptance is not the complete wheel-mode suite. |
| Pinned Goose 1.50.0 rendering | `release.yml` and `ci.yml` | Real pinned-binary checks must run with the required-render setting; skipped optional local checks are not equivalent. |
| Linux amd64 runner build and critical-vulnerability scan | `build-runner.yaml` | Local Docker build passed, but no Trivy scan evidence is claimed. |
| Installer/package checks on the selected artifacts | Release/full wheel suite and [test_release_installer.py](tests/test_release_installer.py) | Candidate source/version changes require evidence for their exact artifacts. |

The local DK048 exception is approved for this hygiene batch only. Do not add a release-CI waiver or remove the test to obtain a green badge. If it fails in the clean release environment, investigate that environment/behavior explicitly.

### 5. Update release-facing documentation before freezing the release

[docs/releases-3.0.md](docs/releases-3.0.md) still opens with a historical `2297b56`/PR #339 snapshot and prose about the vendored runtime. Its statement about remote release existence has not been refreshed in this task. Treat it as stale release narration, not evidence that a tag does or does not currently exist.

Add the user-visible hygiene changes to the release notes and upgrade guide: only three supported agent families; preservation/retirement behavior; enforced project pin; packaged dkd and central runtime; wheel command bodies and overrides; sparse/replacement config; refresh controls; and hosted command-digest requirements. Include the measured performance result accurately and explain the 4.0 deprecation schedule. Make migration instructions explicit for live rc1 consumers, without treating the research kits 009–012 as implemented.

The original plan also retains 34 unchecked illustrative step lines despite later completed task-status paragraphs. Reconcile those into a final amended checklist: mark genuinely completed steps and label superseded examples explicitly, especially the proposed `harnesses.py` deletion and old module names. Do not mechanically tick obsolete acceptance criteria or interpret unchecked historical examples as proof that reviewed implementation is missing.

This is release finishing work, not a reason to reopen unrelated architecture. The current task creates this assessment; it does not silently rewrite release scope or publish those documents.

### 6. Keep publication and shared certification separate

[.github/workflows/release.yml](.github/workflows/release.yml) can build an artifact-only candidate via workflow dispatch. An `rc` tag push also enables its pilot job, which creates a GitHub prerelease. [build-runner.yaml](.github/workflows/build-runner.yaml) publishes the exact scanned image on eligible main/tag events after its build and wheel jobs pass. **Pushing a release tag is therefore a publishing action**, not a harmless way to test packaging.

Shared stable certification is an additional gate. [src/dkify/release_baseline.py](src/dkify/release_baseline.py) requires an accepted `dk.release-baseline.v1` manifest, exact Carbon/dkify sources, immutable API/runner image digests, compatible contracts, and passing evidence for **AT01–AT15**. The canonical shared manifest is maintained in Carbon according to [docs/release-baseline.md](docs/release-baseline.md). No current Carbon deployment or live E2B/ARC/provider acceptance is established by this local work.

The shared baseline currently enumerates five v1 contract identities. The hygiene batch's three byte-frozen v2/v1 files are a different check. Preserving those three files does **not** prove that the shared manifest is certified or current; use the release baseline's actual validation contract.

Do not use `scripts/build-release.py --promote-v230` for this release. That operation is explicitly bound to the historical 2.3.0 release and its immutable assets. A 3.x promotion requires the appropriate reviewed release procedure and certification evidence. There is no PyPI publication performed or proposed by this assessment.

**Exit evidence for stable release:** approved publication operation, retained package and image digests, passing required release workflows, and a validated shared certified manifest with real acceptance evidence. Local unit tests must not be substituted for live cross-system acceptance.

## Recommendations and priority

1. **Retain the completed local checkpoint.** Final CI and dogfood synchronization have passed the agreed gates; preserve their exact evidence and owner changes.
2. **Prepare one bounded release-finishing change.** Align release version/tag intent and refresh release/upgrade documentation. Consider an explicit tag-to-package-version assertion in the release workflow, since the current workflow triggers on `v*` but does not visibly compare tag text to package metadata. This is a recommendation, not an already implemented gate.
3. **Freeze once, build once per candidate, then verify those bytes.** Use a clean release checkout; retain wheel/sdist/checksums/acceptance and the scanned runner image. Do not rebuild after scanning and publish different resolved dependencies.
4. **Run the existing Linux and exact-wheel gates.** Do not broaden the hygiene batch to chase the 40% performance target or implement research kits as part of packaging.
5. **Obtain separate authorization for external delivery.** Push/PR/merge, tag creation, image/release publication, consumer upgrades, Carbon changes and issue edits are not implied by local implementation approval.
6. **Track three nonblocking follow-ups explicitly.** Add the combined seed/contribution lifecycle test, pristine-proof reporting, and a final-worker/child-loop index regression in subsequent preservation work. No concrete release-blocking defect was established for these by the final review.
7. **Keep backlog proposals separate.** Review [the concrete proposal](.dk/plans/2026-09-27-backlog-hygiene-proposal.md) before applying its three edits. Recheck live issue metadata at that time; zero issues were closed here.

## Completion addendum

Final CI at `3bb435d26a9fd0507069284a545fc8b0efa64f6e`: **5,982 passed, 59 skipped, six warnings; one expressly allowed DK048 failure; 481.59 seconds**. Independent fixture-sync review passed. Dogfood `e93046e` is scaffold-only; CHECK reports Up to date and all ten behavior fingerprints match. No runtime/build-input files changed after the verified `4574217` product candidate.

All implementation and assessment work remains local on `feat/hygiene-batch`. No branch push, merge, tag, image/release publication, consumer upgrade or GitHub issue mutation was performed. Root `notes.md` is the requested assessment; version selection and external release operations remain separate work.

## Rulings I made

This chronological summary includes every recorded ruling and its potential cost. The [verification record](.dk/plans/2026-09-27-hygiene-verification.md#chronological-rulings) retains the complete wording and rationale.

| # | Decision | Cost if wrong |
|---:|---|---|
| 1 | Use the approved feature branch in this checkout. | Relocate work before any concurrent session. |
| 2 | Treat six groups as local verification boundaries, without automatic publication. | External delivery remains a later operation. |
| 3 | Review the correctness-verified cache change while its paired benchmark runs. | A review fix could require another timing run. |
| 4 | Accept the 913 KB historical fixture rather than the estimated 400 KB. | Small repository-size increase. |
| 5 | Retain the simple cache and disclose the unmet 40% target. | Further performance work remains necessary for a larger gain. |
| 6 | Detect the stack before the interactive walk. | Revisit ordering if characterization exposes drift. |
| 7 | Temporarily retain unmanifested compatibility writers until Task 5 adds inventory. | Temporary duplication until the ownership transition. |
| 8 | Defer unused Plane/mesh plan parameters until real feature gating exists. | Add the parameters at their first actual use. |
| 9 | Apply the three-family restriction to remote MCP too; retain both Claude variants. | Adjust the remote catalog if the interpretation changes. |
| 10 | Split Task 5 into sequential target, pruning and ownership parts. | More local commits and reviews. |
| 11 | Use Claude for config-less adoption instead of invalid `ai: [default]`. | A legacy project may need explicit supported-target selection. |
| 12 | Reuse nullable seed hashes and contribution receipts as ownership evidence. | Conservative retention or a later provenance-format extension. |
| 13 | Use pinned release hashes for disabled Plane assets. | Unknown historical files remain conservatively retained. |
| 14 | Require explicit sparse/replacement markers; preserve unmarked legacy semantics. | More format documentation and some larger files. |
| 15 | Transfer defaults ownership only for independently pristine, equivalent seeds. | Less footprint reduction for edited or unknown files. |
| 16 | Resolve identity before cache, respecting higher-precedence configuration. | Intentional overrides can hide newer cached metadata. |
| 17 | Keep external/symlink custom price sources read-only during upgrade. | Full legacy config remains until explicitly relocated or edited. |
| 18 | Retain justified adapters and distinct scheduling orchestration. | Some duplicate-looking entry points remain. |
| 19 | Refuse deprecated unscoped rollback, retaining the `None` no-op. | External callers must handle a controlled failure. |
| 20 | Preserve run-ID and exception/return contracts through thin adapters. | Smaller consolidation than the illustrative plan suggested. |
| 21 | Permit declared transforms on present seeds for existing additive alias behavior. | Maintain one optional artifact seam; tombstones still win. |
| 22 | Report blocked required setup as controlled failure after recording safe progress. | Callers must repair/retry instead of accepting partial setup. |
| 23 | Change the moved dogfood test path in a separate scaffold commit. | Revert one local configuration edit if necessary. |
| 24 | Let explicit configure installation restore a missing CI seed. | Maintain an explicit-intent option distinct from automatic reconciliation. |
| 25 | Put only known command words in pin-mismatch remedies. | Users must reenter their private arguments/options. |
| 26 | Retain the old pin when required migration is incomplete. | Callers must handle refusal and retry safely completed partial work. |
| 27 | Keep #245's unimplemented branch-default requirement open. | One issue remains; proposed reduction falls below the original estimate. |
| 28 | Preserve and refuse an unexpected physical central-runtime directory. | Operator intervention is required before rebuilding that installation. |
| 29 | Put fresh wheel-command completion in Task 10 and existing-project migration in Task 11. | Some manifest plumbing moved one task earlier. |
| 30 | Validate raw pin configuration without trapping legacy target repair in full-schema validation. | Non-pin schema errors reach the owning command/check later. |
| 31 | Let `effective(..., None)` follow current-directory resolution; use `packaged()` for defaults. | Callers assuming hermetic defaults must use the explicit API. |
| 32 | Preserve existing model omissions and provider requirements over roster expansion. | Old projects must explicitly adopt newer defaults. |
| 33 | Publish cache data, freshness and ETag atomically in one snapshot. | Tools expecting illustrative per-name YAML files need the documented interface. |
| 34 | Limit no-refresh controls to automatic/optional refresh, retaining explicit network commands. | Fully offline operators must avoid deliberate provider/catalogue commands. |
| 35 | Retain remote `harnesses.py` because its contracts differ from project adapters. | The separate module remains until an equivalent interface exists. |
| 36 | Centralize host private loading while keeping normal imports inside the selected child runtime. | Two documented import boundaries remain and need provenance checks. |
| 37 | Set unspecified compatibility-removal deadlines to 4.0; distinguish announcement from introduction. | Compatibility may remain longer; #443 timing must align. |
| 38 | Keep all 11 proposed duplicate-source issues distinct; propose no closures. | Backlog count does not fall; future consolidation needs explicit requirement transfer. |
| 39 | Finish omitted test-fixture synchronization after scoped review, without another product fix wave. | Extra validation and risk of blessing unintended bytes, mitigated by exact hash/path audit and independent review. |

## Close-out addendum (2026-09-27, later session)

Owner decisions: release identity **3.0.0rc2**; the four working-tree deletions restored; backlog edits, PR closure and follow-up issues authorised; hygiene evidence moved into the repo. The 3.1 entry question (harness vocabulary) is still open and recorded in [the close-out plan](.dk/plans/2026-09-27-hygiene-closeout-and-3.1-entry.md).

What changed after the completion addendum above:

- **The permitted DK048 exception is retired.** The failing test was not a machine artifact. `doctor_checks/runtime.py` read the probe's stdout and ignored its exit code, so a venv whose interpreter dies before printing (a copied uv-managed CPython launcher on macOS) was reported healthy. The probe now reports "interpreter does not run" as its own DK048 finding; two regression tests cover a crashing and a non-executable probe, and the original test builds its venv with symlinks. Gate §1's "only DK048 may fail" wording no longer applies: the suite is expected fully green.
- **Version selected.** `pyproject.toml`, `src/dkify/__init__.py` and the dogfood pin read `3.0.0rc2`; the pin was moved by `dkify upgrade` and `upgrade --check` reports Up to date. `release.yml` now refuses a tag whose text does not match the package version, the assertion recommendation 2 asked for.
- **Release documentation refreshed.** `docs/releases-3.0.md` gains the rc2 hygiene section and a corrected release status; `docs/user-guide/upgrading-to-3.0.md` gains "From 3.0.0rc1 to 3.0.0rc2". The 34 illustrative step lines in the batch plan are reconciled with a reconciliation note and two *Superseded example* labels.
- **Evidence is in the repo.** The six `.superpowers/sdd/…` files the backlog proposal and Task 9 record linked to are copied under `.dk/plans/evidence/2026-09-26-hygiene-batch/` and the links repointed. `.superpowers/` is no longer referenced.
- **Issue operations performed** (live metadata matched the Task 20 snapshot for all three before editing): #245 title and body, #246 title, #443 body, exactly as proposed. PR #302 closed with a reason (Cursor retired). Follow-ups filed: #467 (lifecycle test), #468 (pristine-proof category), #469 (final-worker index regression), label `hygiene-follow-up`.
- **Doctor wording.** The mesh finding recorded above as DK055 is reported by doctor as DK040 on this date; wording is corrected in place, not rewritten.

Still open: pushing the branch, the Linux CI and release gates (§4), any tag push (§6), `QWEN.md` and the `.dk/github-ci.yml` orphan in this repo, and the 3.1 vocabulary decision.

