# dkify 2.2 release reconciliation [NOLOG]

Source starting points: dkify `232dfa6f102388707621d9ccafbb9ca5612e7552`;
Carbon `512c8c63bbde1ff0e9edbe38bbaf329db72ff23e`. Original dirty worktrees are preserved.
Target stable version is 2.2.0; the implementation candidate is 2.2.0rc1.

## Branch disposition

Main retains merged PRs101–106 (unified contracts, image provenance, safe upgrades,
local lineage, Codex result handoff and preservation of preexisting work). Their
remaining remote branches are historical references; no blanket merge or deletion.
Older unified-runtime/release-contracts/pilot branches omit newer main protections.
The fidelity-efficiency working copy contributes complete routing/distributor and
updater units. Goose voice code and CLI registration are deliberately deferred.

The old `feature/002-telemetry-flip-on` branch assumes prior exporter and consent
contracts. Its whole-tree diff removes current receipt/credential/worker code;
it is not a release merge source. Current operational sync preserves explicit
hosted enrollment independently of optional OTLP consent. No default consent flip.

## Open issue reconciliation

| Issue | Disposition and evidence requirement |
|---|---|
| #108 | Fixed recipe escaping; actual Goose1.50 rendering tests include whitespace, quotes, template text and Unicode separators. Close after upstream merge. |
| #97 | Accepted immutable manifest updater replaces moving-main installation; tested checksum/provenance rejection, stable-only policy and rollback. |
| #96 | Digest probing already in main; retain diagnostics tests. Live health is separate. |
| #84 | Lossless migration already in main; reconciliation tests preserve terminal state/responses. Existing hosted archive reconciliation requires live readback. |
| #62 | Reviewer already exists in main, opt-in with failure/rejection semantics. Retain task/reviewer tests. |
| #13, #42 | Export/sync exists; optional OTLP live tenant isolation remains an external acceptance requirement. Do not flip consent from old branch claims. |
| #28 | Authenticated hosted execution requires fresh local/E2B/ARC parity evidence. |
| #48 | Local interpreter, update scan and accepted proposals present; remote scan/slash-command remainder stays tracked. |
| #74, #77 | Shared credential store, broker and compatibility surfaces exist; retain current expiry/revocation/actor tests. Broad legacy CLI retirement remains separate. |
| #90 | Platform command inventory remains a follow-up; provisioning/preview/adoption are not implicit in local-worker release. |
| #67 | Multi-org redesign deferred; one organization per profile. |
| #107 | OTLP provisioning documentation follow-up; not a core runtime gate. |

No issue is closed on test evidence alone where the issue also requires deployed
verification. No branch is retired until unique work and linked evidence are retained.

## Packaging and promotion

`scripts/build-release.py --output <empty-directory>` refuses dirty tracked source,
stamps source provenance and produces wheel, source archive, release.json and
SHA256SUMS. The package release workflow tests the actual installed wheel and
publishes rc tags as prereleases. The image workflow scans and publishes immutable
SHA tags. A candidate package manifest is never an accepted fleet baseline.

Use `gh release download <rc-tag> --repo data-kinetic/dkify`, verify SHA256SUMS,
then `uv tool install ./dkify-2.2.0rc1-py3-none-any.whl` for pilots. Stable
`install.sh` requires DKIFY_MANIFEST pointing to an explicitly certified baseline.
It validates the wheel digest/provenance in an isolated bootstrap, then the packaged
full baseline validator and updater verify before atomic activation. No moving-main
fallback, repository overwrite or database downgrade is performed.

Stable promotion requires fresh AT01–AT15 evidence, particularly real local/E2B/ARC
parity and adverse outcomes (AT05/06), and narrowed GitHub grants with expiry/revoke
(AT14). Rebuild stable2.2.0 once after pilot approval, test those exact artifacts,
then bind exact API/runner image digests and five JCS contract hashes in Carbon's
shared baseline. Retain the prior wheel/image/configuration for rollback.
