---
id: "017"
title: "Prepare a clean, portable public dkify repository"
version: "1.2.0"
created: "2026-10-21"
updated: "2026-10-22"
status: "ready"
owner: "Nick King"
repository: "data-kinetic/dkify"
baseline: "e8fa348e79eab9cd6c6adf31071e58a026b08289"
tool_version: "3.10.1"
sources:
  - "Read-only public-readiness audit, 2026-10-21"
  - ".dk/runs/public-readiness-audit-20261021.json (local supporting evidence)"
---

# Intent: Prepare a clean, portable public dkify repository

## Outcome

Present dkify as a small, understandable open-source scaffolding tool that a new user can install without private access. The public source tree contains the runtime, required shared assets, useful tests, concise documentation and supported maintenance tooling. Private briefs, operational state and obsolete artifacts are removed from the publication surface after preservation and review.

This intent is the execution brief for the cleanup. It records the audit and proposed work; it does not claim the repository is ready or authorize a visibility switch. Create feature specs and their implementation plans for the workstreams before editing product code. Each resulting feature records this intent's path and document version in its memory.

## Preparation included in PR #821

Nick separately authorized removing root `briefs/`, `_research/` and local agent/Archify working artifacts from the repository. This PR removes the four tracked briefs, 31 research files and the tracked generated `.codex/hooks.json`; ignores local agent/editor/diagram folders; and replaces live research references with a concise development guide. Existing ignored local outputs are preserved, and sync regenerates hook configuration locally after the tracked deletion. Required packaged templates/fixtures remain in `src/dkify/share/`.

Historical inputs remain retrievable at baseline `e8fa348e79eab9cd6c6adf31071e58a026b08289`; see [the development guide](../../docs/development.md#historical-inputs). This is current-tree preparation only. The dated audit below still describes the pre-cleanup baseline; W1 must refresh it. No history/branch deletion, private archive clearance, runner/security-setting change, release or visibility switch is included. Remaining workstreams are still pending.

## Licensing progress in feature 822 (2026-10-22)

Nick approved Apache-2.0 for dkify-owned work and MIT-0 for the exact reusable scaffold assets, named Data Kinetic Corp as the copyright holder, and confirmed ownership and Apache-2.0 permission for the vendored dkav3 schema/corpus. Feature 822 adds the license texts, NOTICE, contribution terms, file map and matching package/container licensing inputs. See [LICENSING.md](../../LICENSING.md), [the rights/provenance review](../../docs/licensing-review.md) and D-20261022-open-source-license.

This completes the license-policy/text portion of W2 only when its PR is merged. It does not complete contributor/import provenance, transcript/privacy, container component/source obligations, history/hosted-surface review, or the full W2 publication decision. W1–W9 remain governed by their entry/exit criteria. The following table retains its original dated baseline; its MIT/no-LICENSE observation is historical rather than the current licensing state.

## Current state (verified 2026-10-21)

Audit baseline: `e8fa348e79eab9cd6c6adf31071e58a026b08289`. Counts below describe that baseline, before the numbered-intent migration; refresh them before execution.

| Area | Observation | Consequence |
|---|---|---|
| Repository | Internal; 659 tracked files, 5,522,691 bytes | Current tree is small enough for a complete disposition manifest |
| License | Metadata says MIT; no tracked LICENSE/COPYING, GitHub recognizes none | Restore owner-approved license text and review publication rights |
| Public entry point | README says 3.8.0; checkout is 3.10.1; instructions assume private access | Update installation, versions and supported capabilities |
| Maintenance history | `.dk/` 154 files; `_research/` 31; `briefs/` 4 | Separate public design documentation from private delivery history |
| Legacy state | Tracked `.dk/dkify.sqlite`, 159,744 bytes, contains 8 runs, 49 work items and 1 model review | Privately archive, inspect and remove operational state from source |
| CI | `pull_request` jobs can select internal `trinity` runners via `CI_RUNNER`; main has no active branch rules | Public PR trust boundary and main protection must be addressed before cutover |
| Security settings | Secret scanning, push protection and dependency security updates disabled | Review availability, configure and verify supported protections |
| Historical exposure | 2,356 workflow runs; 1,555 artifacts | Review content and retention before conversion exposes Actions history |
| Container | GHCR package is private; image tooling exists but first publication proof remains held | Keep optional; do not promise anonymous image pulls or proven publication |
| Git inventory | 99 local branches; 127 live remote branches; 17 worktrees | Use an explicit retirement list, preserving unique and dirty work |
| Held work | PR #806, `742-product-model`, awaits private T017 proof | Preserve branch, worktree and evidence; cleanup cannot treat it as abandoned |

### Packaging and installation evidence

Local builds were made from an archived checkout in temporary directories; no artifacts were published and the machine installation was not replaced.

| Artifact / smoke | Result | Required follow-up |
|---|---|---|
| Direct wheel | 138 files, 433,625 bytes; includes commit stamp; no briefs/research/database | Preserve the narrow runtime payload |
| Source distribution | 660 files, 1,533,843 bytes; includes internal briefs/research/plans/database | Introduce an explicit, reviewed source-distribution allowlist |
| Wheel rebuilt from sdist | 137 files; loses `_build.json` and the commit suffix | Preserve build identity through the source round trip |
| Isolated Python 3.14 macOS install | Setup/init/sync checks pass; 31 initialized files; generic 9-line principles seed | Repeat on clean supported platforms without real home state |

The required vendored schema is present in the wheel at `dkify/share/contracts/dkav3.app.v1.schema.json`. Packaged tag self-test fixtures under `src/dkify/share/data/tag-tests/` are runtime assets, not disposable test clutter.

### Privacy review limits

A bounded provider-token/private-key pattern scan examined 9,992 reachable Git blobs (173,769,273 bytes), without emitting matched values. It found 112 matching blobs: 110 fixture/test blobs and two historical example documents with AWS-shaped placeholder strings. No live credential was confirmed. This is **not publication clearance**: no dedicated entropy/provider-aware scan, complete PR-only-ref review, workflow log/artifact content audit, or proprietary prose/third-party rights review has been completed.

The six pre-existing untracked roots (`.archify/`, `.cursor/`, `constitution.md`, `dkos-intent-sync.md`, `intent.md`, `strategic-proposition.md`) are local material, not tracked publication content. Preserve and classify them separately; do not use `git clean -fd`.

## Proposed public folder structure

Keep root files limited to common project entry points and files tools require. Do not create empty directories or move working code simply to fill this sketch.

```text
README.md                      # purpose, quick install, first workflow, links
LICENSE                        # owner-approved license text
CONTRIBUTING.md                 # contribution flow, checks, attribution policy
SECURITY.md                     # supported versions and private reporting route
CHANGELOG.md / UPGRADING.md     # release history and migration guidance
AGENTS.md / CLAUDE.md           # concise maintainer/agent instructions
pyproject.toml / uv.lock        # build and dependency inputs
install.sh / .python-version    # supported installation/runtime inputs
src/dkify/                     # CLI and all required shared assets
tests/                         # unit, acceptance and synthetic fixtures
schemas/                       # public data contracts
docs/
  installation.md              # advanced/platform-specific instructions
  development.md               # setup, checks, contribution architecture
  architecture.md              # curated public design, replacing internal research links
  intents.md                   # numbered brief convention
  integrations/                # approved optional integration guides, when needed
  maintainers/                 # public-safe maintenance/release procedures
scripts/                       # supported, documented development/release helpers
containers/dkify/              # optional container feature, if retained
.github/                       # public-safe CI, templates and ownership
.dk/
  config.toml                  # repo workflow configuration
  memory/                      # local maintainer principles and public-safe decisions
  intents/                     # numbered briefs with in-file metadata
  specs/                       # active/useful public-safe specs and their plans
```

Feature implementation plans remain `.dk/specs/<feature>/plan.md`. Standalone briefs use `.dk/intents/NNN-descriptive-slug.md`; date, document version, status, owner and baseline belong inside. Do not create a replacement root `plans/`, a second constitution, or a public archive full of private material.

## File disposition rules

W1 produces a manifest covering **every tracked path**, with current path, proposed destination, retain/move/private-archive/remove decision, reason, dependencies and validation. This table gives the initial decisions, subject to that inventory.

| Current material | Proposed disposition | Verification before removal/move |
|---|---|---|
| `src/dkify/`, required `share/` assets, installer and build inputs | Retain as product | Package manifests, isolated install and CLI/scaffold smoke |
| `tests/`, `schemas/`, public fixtures | Retain as maintainer source; sanitize private examples | Full tests and schema/tag conformance; runtime tag fixtures preserved |
| `briefs/`, `_research/` | Removed from current tree by the owner-authorized preparation above; concise guidance lives in `docs/development.md` | Originals remain in pinned Git history; historical/privacy review and private archival remain W1/W6 work |
| `.dk/dkify.sqlite` and any related operational state | Private backup then remove tracked database; narrowly ignore recurrence | Verify backup restore/integrity; confirm no active reader or migration needs it |
| `.dk/intents/`, `.dk/specs/`, `.dk/memory/` | Keep active and useful public-safe material; privately archive/sanitize internal delivery history | Preserve #806 and unresolved work; review owner decisions, customer/operator details and embedded evidence |
| `docs/agent-onboarding.md` | Split useful public maintenance guidance from private handoff; archive private original | No public dependency on mailbox paths, private hosts or owner-only operational context |
| `.github/runners/` and internal runner runbooks | Private operations archive; public CI docs describe required behavior | Owner verifies runner settings separately; no host changes in a documentation move |
| `image/` | If supported, move to `containers/dkify/` as one complete change | Update workflows, build contexts, release helper and tests; preserve old-ref reproduction behavior |
| `scripts/release_image.py`, `scripts/bump_version.py` | Retain if their supported feature remains | Existing release tooling tests; no workflow dispatch or publication required |
| `scripts/dk_clean.py`, `scripts/context_mode/`, replay/migration helpers | Classify individually; retain documented users, archive only obsolete tools | Check shared config references, callers, tests, fixtures and replacement instructions |
| `.env.example`, editor/agent configuration | Retain only generic supported configuration | Names/examples only; no real environment values, credentials or local absolute paths |
| Local agent/editor/diagram folders | Root-anchored ignores added by the preparation above; tracked hook config removed | Prove clean-checkout sync recreates supported surfaces; packaged templates remain installed assets |
| Other untracked root drafts and generated local state | Preserve privately or apply narrowly scoped ignores after review | Record classification, avoid global blanket ignores and destructive cleanup |

A removal from the current tree, or a move into `archive/` in the same public repo, does **not** remove historical exposure. W6 addresses history and hosted artifacts separately. This intent itself contains internal audit context and must receive the same publication review.

## Workstreams and execution order

Dependencies: W1 → W2 → W3/W4/W5 → W6/W7 → W8 → W9. W3, W4 and W5 may be separate PRs after the publication boundaries are agreed; each uses its own feature plan/tasks. W7 needs W1 backups and W6's history decision before deleting refs. A branch move does not replace integration tests.

### W1. Freeze the inventory and preserve work — P1

- **Problem:** Cleanup could discard unique commits, dirty plans or operational evidence.
- **Do:** Refresh tracked/untracked/ignored path and size inventories, branches with exact tip SHAs, tags, worktrees, open/closed PRs and hosted artifacts. Produce the file disposition manifest and a private backup manifest. Back up necessary Git refs and non-Git/dirty work outside public Git; prove recovery of a sample before changes.
- **Done when:** Every tracked path has a disposition; every retirement candidate has an exact tip and preservation decision; private backups are readable and one restore has been exercised. Store public-safe evidence with the feature and sensitive evidence privately.
- **Constraints:** Never publish a private backup bundle or create public safety tags containing rejected material. Preserve published tags and consumer 40-hex pins.

### W2. Agree publication boundaries and legal/community inputs — P1

- **Problem:** MIT metadata alone supplies no license text, and some vendored designs/assets originate in private repositories.
- **Do:** Present Nick with the complete content manifest, proposed license/copyright text, private-origin schema/corpus/integration rights questions, retained container scope and history options. Identify a monitored private security-reporting route and maintainers for ownership rules. Recommend retaining the optional container feature unless the owner chooses retirement.
- **Done when:** Owner-approved publication scope, license text, third-party notices/rights dispositions and contact/ownership entries are recorded. Unresolved rights or confidentiality items explicitly block publication.
- **Boundary:** Do not invent permissions for third-party assets or change legal policy from an agent's assumption.

### W3. Scrub the current tree and consolidate folders — P1

- **Problem:** Briefs, research, state and operational handoffs obscure the installable tool.
- **Do:** Review the manifest as a dry run, then execute exact approved dispositions in reviewable PRs. Extract durable public architecture/development guidance, remove archived internal source from the publication tree and consolidate supported container/docs content. Replace all live references to moved paths, including AGENTS.md, workflows, scripts and tests; retain useful tests and contracts.
- **Done when:** No legacy SQLite state or approved private/obsolete briefs remain tracked; root and directory contents match the accepted target map; repository links and script/build contexts resolve. Active work and user-owned local drafts remain preserved.
- **Proof:** Before/after manifest, path-reference audit, focused affected tests and full integration gate. Container movement, if selected, proves current build and documented reproduction of earlier supported refs.

### W4. Bound distribution contents and preserve build identity — P1

- **Problem:** The sdist currently collects internal tracked files and loses the commit stamp when rebuilding a wheel.
- **Do:** Define explicit reviewed sdist/wheel payloads in the existing build system. Preserve version/commit identity through direct wheel and sdist→wheel paths. Keep required shared contracts, templates and tag self-tests. Add focused manifest/stamp regression checks rather than depending on `.gitignore` alone.
- **Done when:** Direct wheel, sdist and rebuilt-wheel manifests contain only approved contents, all runtime assets are present and both installed wheel paths report the intended version/commit. Run setup/init/sync in a temporary home; prove user-owned memory/overrides are preserved.
- **Boundary:** Local build verification only. Existing no-wheel/no-GitHub-Release publication policy remains until Nick changes it.

### W5. Make the public entry point and contribution path accurate — P1

- **Problem:** README/version/access assumptions and community files do not match a public project.
- **Do:** Write a concise README with anonymous installation path, supported platforms/Python, a minimal first workflow and links to deeper docs. Verify installer behavior without `gh` or private credentials for the normal path. Add LICENSE, CONTRIBUTING, SECURITY, issue/PR templates and CODEOWNERS using approved text and actual maintainers. Explain optional private integrations separately and report the container's actual availability.
- **Done when:** A new reader can install/use the CLI from public instructions without organizational infrastructure. Contributor checks match CI; supported versions and reporting routes are clear; no stale 3.8.0/current-version claim or unproved image-publication promise remains.
- **Policy:** Review attribution rules for outside human contributors with the owner; do not silently force the tool's service identity onto their work. Keep dkify maintainer principles local and consumer seeds generic; do not add a new constitution override.

### W6. Clear history, logs and artifact publication risks — P1

- **Problem:** Tree cleanup leaves old blobs, PR refs, workflow logs and artifacts accessible after conversion.
- **Do:** Run a dedicated redacted secret scanner over the approved publication ref set, including reachable history, all remote branches/tags and obtainable PR refs. Manually review private prose, legacy state, vendored rights and every candidate finding. Inventory/review historical Actions logs, artifacts and issue/PR attachments; archive/remove restricted material under an approved retention plan. Keep narrow synthetic-fixture allowlists so SECRT violation tests still work.
- **Done when:** A dated publication-clearance record lists scope, excluded/unavailable surfaces, findings/dispositions and reviewer. All unresolved blockers prevent W9. No matched credential values appear in reports.
- **If history is unacceptable:** Present options before rewriting: retain existing pinned history privately and prepare a curated public export/new repository, or approve coordinated history/pin migration. No force rewrite, tag replacement, new repository work or consumer migration without direct owner approval. Rotate any confirmed exposed credential through the authorized owner process; rewriting alone does not revoke it.

### W7. Retire branches and worktrees safely — P2

- **Problem:** Stale refs and worktrees clutter maintenance and can expose material outside main.
- **Baseline:** 34 remote branches and 45 local branches excluding main are ancestors of main. Another 92 remote tips are not ancestors; that does not prove 92 unfinished features. Four secondary worktrees contain untracked plan notes; preserve those files before removal.
- **Do:** Refresh exact-tip inventory. Associate each candidate with merged/superseded/held PR evidence and unique commits. Prepare an explicit delete/keep/defer list for owner review. Retire approved clean worktrees and branches only if their tips still match that list; stop on any change. Reconcile unmerged/nonancestor branches individually rather than force-deleting them.
- **Done when:** Every remaining branch/worktree has a named purpose; approved obsolete ones are retired; unique commits and dirty files are preserved. PR #806 and release/security branches stay protected unless directly resolved by the owner. Keep every published tag and exact consumer SHA.
- **Boundary:** No `git clean -fd`, blanket force-delete, `push --mirror`, or treating branch deletion as historical scrubbing. Release branches `release/2.4`, `release/2.x`, `release/3.0` require their support-policy decision; 3.0 remains security-only meanwhile.

### W8. Prove CI isolation and whole-project behavior — P1

- **Problem:** Public PR execution must not reach internal runner infrastructure or privileged credentials.
- **Do:** Route untrusted PRs to GitHub-hosted runners, use minimal token permissions, pin actions as appropriate and keep privileged publication jobs restricted to trusted events/refs. Owner-controlled runner-group settings must exclude this public repo or restrict access to trusted workflow refs; a conditional `runs-on` alone cannot protect a pool from a hostile workflow edit. Configure main protections against actual required check names, review rules and supported security features. Verify fork approval rules when GitHub makes them available.
- **Done when:** An untrusted fork PR cannot obtain an internal runner or privileged secret; required branch checks block a failing PR. Full configured tests and affected image/tooling checks pass; serial timing checks are assessed separately. Existing Python 3.15 canary remains explicitly nonblocking unless the owner changes that policy.
- **Proof:** Workflow diff plus repository/runner-group settings evidence, protected-branch check and clean install smoke on supported macOS/Linux environments. Keep Actions disabled/restricted during cutover if public-only fork controls cannot be safely verified beforehand; complete the actual fork test in W9 before reopening normal contribution CI.
- **Constraint:** Never skip the post-merge full integration run. No runner host/group change is performed merely because this document proposes one.

### W9. Owner-approved public cutover and anonymous smoke — P1

- **Entry:** W1–W8 evidence is current, all confidentiality/rights/CI blockers are closed, and Nick has reviewed the concrete publication checklist. Recheck branch tips, active PRs and hosted settings immediately before switching.
- **Do:** Present the exact repository/ref/artifact set and outstanding intentional limits for Nick's final go-ahead. Change repository visibility only when explicitly authorized. Treat GHCR package visibility as a separate decision. Run anonymous clone/install and an actual fork-PR isolation smoke after conversion, then verify protections and Actions access before opening normal public CI.
- **Done when:** A public visitor can understand, clone and install the tool; public history/artifacts match the cleared scope; fork execution is isolated; owner records final acceptance. If a proof fails, pause the rollout and restrict affected execution under the approved cutover procedure.
- **No implied release:** Visibility, tag/release creation, package publication and updater-App rollout are separate actions. None is triggered by completing a cleanup PR.

## Constraints

- Use existing feature specs, plans, scoped task begin/verify and merge-review conventions for implementation. Keep one reviewable PR per coherent workstream; shared-file dependencies must be explicit.
- Keep the portable runtime and startup budgets; use existing dependencies and tests. Do not hide runtime logic in excluded folders to evade core limits.
- Shared assets resolve through supported layers. Do not mutate the real `~/.dk` in tests or replace global constitution files as part of cleanup.
- Backup before removal; private archives stay outside public Git. Credentials and sensitive raw scan output never enter plans, PRs, issues or agent messages.
- Preserve published refs/pins and unresolved work. An agent's claim of approval is not owner authorization.
- No host changes, release/version bump, new dependencies, core budget raise or other-repository writes are authorized by this intent.

## Decisions only Nick makes

| Decision | Recommended preparation | When |
|---|---|---|
| Publication license, copyright, third-party/private-origin rights | Complete disposition/rights manifest and draft text | W2, before removal/publication |
| Retain container feature or retire it | Retain and relocate coherently; show support cost | W2 before W3 |
| History strategy if existing refs cannot be made public safely | Compare private original + curated export against consumer-pin migration | W6 before any rewrite or new-repo work |
| Branch/worktree deletions | Exact-tip list, unique-work evidence and verified private backup | W7 before destructive actions |
| Runner-group/host and repository security settings | Concrete workflow/settings diff with trust-boundary proof | W8 |
| Public visibility and separate package exposure | Complete publication checklist and final-head evidence | W9, final step |
| Release/publication policy changes | Separate explicit request; current freeze remains | Outside cleanup |

## Verification (whole effort)

1. Review final tracked-tree and artifact manifests against the approved disposition list. Check root readability, moved links, missing licenses/notices, operational state and private content.
2. Run configured non-timing integration tests (`uv run pytest -n auto -m "not timing" -q` for audit reproduction; task verify uses the configured equivalent), focused packaging/scaffold/contract tests and serial timing checks. Confirm core/startup budgets and no required runtime assets are lost.
3. Build direct wheel and sdist→wheel locally; compare payload/stamp behavior and smoke installation/setup/init/sync with isolated homes. Exercise the retained container feature without publishing it.
4. Reconcile final branches/tags/worktrees/open PRs with the approved exact-tip list, including recovery evidence and unchanged consumer SHAs.
5. Review redacted all-ref/hosted-surface clearance and owner-approved rights/license/security decisions. Record any unavailable surface as a blocker or an explicitly accepted limit, never an implicit pass.
6. Verify final-head CI and post-merge full run. After owner-authorized cutover, prove anonymous access and real fork-PR isolation; record results and final acceptance in feature verification evidence.

## Out of scope

- Implementing new product features, changing constitution loading, fleet integrations or consumer pins.
- Deleting unsupported-looking source/tests without dependency review.
- Publishing wheels, GitHub Releases or container images to demonstrate cleanup.
- Treating moving files as erasing Git history or declaring secret clearance from the initial bounded scan.

## Evidence and source guidance

The dated findings above are copied from the local audit so this brief is usable without its temporary build outputs. Reproduce inventories before execution. GitHub's documentation supports the cutover boundaries:

- [Secure use of Actions](https://docs.github.com/en/actions/reference/security/secure-use): public self-hosted execution needs a strict trust boundary; ephemeral/JIT runners alone do not establish it.
- [Changing repository visibility](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility): review the consequences for Actions history and other repository surfaces before conversion.
- [Licensing a repository](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository): include the approved license text in the source.
- [Package access and visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility): repository and package exposure require separate verification.

## Open questions

No answer is needed to retain this intent or start the reversible inventory work. The owner decisions above remain explicit gates for their dependent actions; elapsed time is not approval.
