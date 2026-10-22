# Research: Public readiness

**Source**: intent 017 v1.2.0 · **Baseline**: `aa39fae4c051017505a9b9125507b39ca721a2bb` · **Observed**: 2026-10-22

## R1 — Current state and conditional PR integration

**Decision**: Plan against licensed main and preserve PR #806 unchanged. Its five recorded checks succeeded at `d89d83d586500506d587c827cf491ecfb86cd53d`, but it remains draft, conflicts with main and holds T017 for Philipp's private proof. Merge-tree finds the old plan-directory location conflict and content conflicts in AGENTS.md, test_context_truth.py and test_skill_lint.py. Its new dk-model skill is not in the exact MIT-0 list. It does not satisfy Nick's conditional merge instruction.

**Rationale**: Old green checks do not validate a conflicted integration or waive an explicit proof hold. No conflict resolution or private proof is part of this readiness feature. If #806 changes/lands later, refresh inventory, license scope, integration and publication evidence before proceeding.

**Alternatives**: Merge despite the hold/conflicts (rejected); silently drop the branch as obsolete (rejected).

## R2 — Inventory, recovery and private evidence

**Decision**: Add one repo-only stdlib helper, `scripts/public_readiness.py`, for bounded inventory, backup/restore proof and structural report verification. It has no delete, settings-change or publish command. Use existing dkify emit/proc conventions for scoped state changes and child groups. No runtime/core command or new dependency.

**Evidence**: Current inspection finds 742 tracked files, 104 local branches, 263 remote-tracking refs, 47 tags and 17 worktrees; five worktrees are dirty, including this planning checkpoint. These observations are not an exhaustive manifest or backup. Existing `scripts/dk_clean.py` reaps Docker resources and is not a repository preservation tool.

**Design**: Raw item lists, branch/worktree paths, source archives and hosted output stay in an owner-selected private directory outside every publication worktree, with restrictive ownership/modes and atomic writes. Public summaries contain scope digests, counts and opaque finding IDs. Inventory Git refs plus detached HEADs, stashes/reflogs and consumer pins; a bundle of branch refs alone is insufficient. Capture staged/unstaged state, modes and symlink metadata without following external links. Do not traverse DK-OS connection state or archive the machine's real dkify home. Compare identities before/after capture; drift invalidates the snapshot. Prove restoration in isolated temporary repos before removal.

**Alternatives**: A new product CLI (unnecessary); reuse the Docker reaper (wrong resource model); copy only committed files (loses dirty work); backup inside public Git (exposes restricted material).

## R3 — Packaging and identity: reproduced defects

**Decision**: Configure explicit existing Hatch source/wheel selections; add the existing ignored `_build.json` to the source target's artifacts as well as the wheel. Preserve the canonical installer's/image builder's valid stamp. Do not add a custom build hook or invent identity for unstamped inputs.

**Evidence**: A private scratch copy of immutable main was stamped, built offline with hash-checked existing constraints and rebuilt from its source archive. The source archive had 743 entries, included the legacy database, feature plans and internal runner files, and omitted the stamp. The direct wheel retained the full source SHA; the rebuilt wheel did not. See `research/packaging-baseline.json`. No build artifact was published and no real installation/home was changed.

**Payload proposal**: `src/dkify/`, pyproject.toml, uv.lock, README.md, LICENSE, LICENSES/, NOTICE, LICENSING.md, THIRD_PARTY_NOTICES.md and REUSE.toml, plus a valid canonical build stamp when supplied. Tests and public maintainer tooling remain in Git; internal plans/state/runner definitions remain out of installable archives. Final exact payload is part of the owner's content packet. Existing license-payload and Context Mode separation checks remain enforced.

**Source**: [Hatch build selection/artifacts](https://hatch.pypa.io/latest/config/build/) documents explicit targets and inclusion of VCS-ignored build artifacts. A new hook/dependency is unnecessary for the measured loss.

## R4 — Container consolidation

**Decision**: Propose the brief's `image/` → `containers/dkify/` relocation only after the owner's retain/relocate decision. Move the Dockerfile, ignore file, build constraints, builder pins and README together. The release helper selects the layout from the target commit's tree: new layout when present, legacy layout for supported old refs. A malformed new layout must not fall back to live defaults. Preserve all refs/pins and authentication/hash/snapshot constraints.

**Consumers read**: release_image.py, bump_version.py, image/release-image workflows, README, UPGRADING, AGENTS, development guide, test_image_definition.py, test_release_image_script.py and test_licensing.py. Publish tests import the helper and must run too. Historical evidence retains its pinned paths; live references are updated or deliberately replaced with durable guidance.

**Alternatives**: Retire containers (owner option, not assumed); move the folder without changing release contexts (breaks builds); modify old tags (forbidden).

## R5 — Hosted settings and contribution isolation

**Decision**: Prepare hosted-only public contribution CI and an owner-reviewed settings diff; apply no policy in this planning run. Verify effective repository/organization/enterprise runner access and branch rules, rather than treating a runs-on expression or inaccessible endpoint as protection.

**Observed**: Repository visibility is internal/nonpublic. The one active ruleset protects v-tags from update/deletion/non-fast-forward; it does not protect main. The legacy main-protection endpoint returns 404. Actions permits all actions with no required SHA-pinning setting; security scanning/push protection/security updates are disabled. Four observed org runner groups disallow public repositories, but complete effective access and repository-level runners still require verification. Do not re-enable public runner access as an expedient. Current CI/tag workflows can select CI_RUNNER; the internal heartbeat also uses it and writes operational issues. An owner-approved archival/monitoring disposition precedes retiring those source definitions; no host/other-repository migration is implied.

**Sources**: [Actions security guidance](https://docs.github.com/en/actions/reference/security/secure-use) supports restricted runner access and minimal token privileges. [Visibility guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility) identifies Actions history/log exposure. These are implementation constraints, not permission to change policy.

## R6 — Dedicated scanning and unavailable coverage

**Decision**: Propose a checksum-pinned Gitleaks v8.30.1 binary for dedicated pattern/entropy review, conditional on owner approval to acquire/use the audit tool. It is not installed locally and is not a runtime/build dependency. Record release/asset/checksum/rule identity before execution; no latest-version download in a proof.

**Method**: Scan an isolated private mirror containing the approved branches/tags, retained consumer objects and obtainable PR refs. Use full redaction and private reports; scan decoded hosted downloads separately with explicit archive/size/decoding limits. Convert only allowlisted metadata to public summaries. Seed synthetic history/ref/hosted controls to prove scope and redaction; narrow fixture exemptions are reviewed. Credential scanning does not establish rights or confidentiality clearance: review private prose, transcript reductions, imports, earlier grants and every finding manually. An unavailable exposed surface blocks publication; a curated private-original/public-export alternative needs its own owner instruction and consumer-pin plan.

**Source**: [Gitleaks documentation](https://github.com/gitleaks/gitleaks) describes git/dir modes, log selection, redaction and explicit archive/decoding limits. [Pinned release observed](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1). No scanner acquisition or scan is performed by dk-auto.

## R7 — Owner decisions and public onboarding

**Decision**: Reuse the licensed policy and preserve valid earlier grants. Prepare an unresolved rights/contact/maintainer/container/scanner packet, not new inferred legal answers. The security address/team, CODEOWNERS handles, outside-human attribution policy and Context Mode disposition require actual owner input before those public files ship. No placeholder contact is a valid implementation.

**Onboarding proposal**: Explain restricted access conditionally while the beta remains internal; document the anonymous source path for when it is public, with Git/uv prerequisites and optional agent choice. The installer's implementation already makes gh optional. Test this with isolated Git/HTTP shims and later actual public access. Never promise anonymous GHCR pulls, automatic supported activation on unproven platforms or unrestricted legacy migrations.

**Source**: [Package access/visibility guidance](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility) distinguishes repository access inheritance from package visibility. Repository conversion is not permission for package exposure or release creation.

## R8 — Execution decomposition

**Decision**: Seven proposed stages: preservation; owner scope gate; tree/distribution/onboarding preparation; history/hosted review; approved retirement; isolation/integration; separately approved cutover. Scope-lock tasks replace conservative directory bounds with exact approved file lists before cleanup. Every later stage requires refreshed evidence, not a copied old approval. PRs/merges are implementation workflow steps, not authorized by this planning commit.

All research needed to design the plan is resolved. Future owner execution decisions are modeled as explicit held tasks; no Pending clarification is being treated as approval.
