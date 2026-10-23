# Licensing scope and publication evidence

**Original licensing review**: 2026-10-22 · **Baseline**: `8947d8ab` · **Feature**: `822-open-source-licensing`

Nick authorized implementation of the Apache-2.0/scoped MIT-0 proposal and a commit/PR to main. He supplied **Data Kinetic Corp** as the legal copyright-holder name. He separately confirmed: "Yes, Data Kinetic Corp owns them and authorizes Apache-2.0" for the vendored dkav3 schema and conformance corpus on 2026-10-22. These authorizations do not establish rights to independently owned material or approve making private repository contents public.

## Applied policy

- Apache-2.0 is the default for dkify-owned source and documentation, with exact MIT-0 scaffold paths in REUSE.toml.
- Standard texts, NOTICE, scope/provenance guidance and the file map are included in distribution license files; container build inputs and labels match them.
- The Context Mode wrapper's former UNLICENSED metadata becomes Apache-2.0; the separately installed Elastic-2.0 dependency and all transitive lock entries retain their licenses.
- The vendored dkav3 schema/corpus have an explicit Apache-2.0 annotation based on the owner's confirmed authority; no contract bytes or source pins change.
- Existing valid MIT grants and third-party notices are preserved. This PR does not determine the legal effect of every historical metadata declaration.

## Rights and publication disposition

| Material or decision | Evidence | Status / next action |
|---|---|---|
| Current dkify licensing policy and holder | Nick's explicit implementation instruction and holder answer in this session | Approved for dkify-owned material; use Data Kinetic Corp without inventing an incorporation year or contributor assignment |
| Reusable scaffold scope | Individual reviewed paths in REUSE.toml; no blanket share-directory exception | Applied; new paths require explicit review |
| dkav3 schema and conformance corpus | app.py pins platform-v1.0.0 / f3f78f16; corpus README records origin; Nick explicitly confirmed Data Kinetic Corp's ownership and Apache-2.0 authority on 2026-10-22 | Approved for these vendored files; preserve provenance, bytes and source pins |
| DK-OS attribution fixture and legacy contract inputs | Attribution fixture comment and schemas/contracts/README.md source/digest table | Provenance retained; verify ownership, incoming rights and intended publication scope before public cutover |
| Transcript-derived fixtures | tests/fixtures/transcripts/README.md records retained real timestamps/counters and reductions | Privacy/confidentiality/rights disposition pending; do not label the fixtures wholly synthetic |
| Context Mode | Pin/lock record Elastic-2.0 at 1.0.169; D011 retains unanswered license questions; exclusion test prevents vendoring | Dependency terms retained; optional-use/service/distribution review remains pending independently of the wrapper license |
| Existing contributors and earlier MIT representations | Git history and prior project metadata | Complete a contributor/provenance review; preserve valid grants and seek any missing authority rather than assuming the commit's display author proves ownership |
| PyYAML | pyproject.toml and uv.lock; upstream 6.0.3 LICENSE | Separately installed MIT dependency; retain its actual notices when redistributing |
| Container | Pinned Dockerfile inputs and per-digest SBOM workflow | dkify licenses carried through; complete component notice/corresponding-source review before public image distribution |
| History and hosted surfaces | Intent 017 records limits of the earlier bounded scan | Full reachable-ref, private-content, hosted artifact/log and rights review still pending |

Unresolved entries block public publication of the affected material. Intent 017 remains the publication checklist; no entry above claims that this licensing PR completes W2 or the repository's overall public-readiness review. The repository stays private unless the owner separately authorizes cutover after reviewing concrete evidence.

## Historical feature 822 verification record

- Focused licensing, image-definition and Context Mode package-exclusion regressions passed. They cover exact MIT-0 paths, modified/broad grant rejection, unchanged dkav3 schema bytes, license-input closure and optional dependency separation.
- A temporary wheel and source distribution were built with the image's hash-checked build constraints. All seven declared licensing payloads matched source bytes; wheel metadata reported `Apache-2.0 AND MIT-0`, and the wheel contained no Context Mode package.
- An offline installation of the temporary wheel into an isolated virtual environment retained the same seven license files and license expression.
- `uv lock --check`, `git diff --check` and the feature graph check passed; serial timing tests passed.
- The full configured non-timing gate is required by `dkify task verify T001`; its task-attempt record and green task commit provide the final outcome. The PR's image checks provide actual container build/smoke evidence beyond the local build-context regression.
- The first full attempt stopped on the former Context Mode whole-lock digest. The corrected pin additionally proves that reverting only the wrapper's license value restores the original lock bytes; no dependency version, integrity, source or license changed. Actual-upgrade test source copies also carry the declared license files so the fixture represents a complete buildable checkout.
- The real CLI apply/repeat/resume/rollback/provenance acceptance test passed with that complete source fixture, proving the new license inputs are present through the actual candidate-build path.

No wheel, source archive, image or GitHub Release is published by this work. These checks establish licensing/distribution consistency, not ownership of every historical contribution or clearance of private content.

## Source references

- [Apache-2.0 standard text](https://www.apache.org/licenses/LICENSE-2.0.txt)
- [MIT-0 standard text](https://opensource.org/license/mit-0)
- [REUSE file-map semantics](https://reuse.software/spec-3.3/)
- [Hatch license metadata](https://hatch.pypa.io/1.16/config/metadata/)
- [PyYAML 6.0.3 license](https://github.com/yaml/pyyaml/blob/6.0.3/LICENSE)
- [Elastic License 2.0](https://www.elastic.co/licensing/elastic-license)
- [Developer Certificate of Origin 1.1](https://developercertificate.org/)

## T036 technical review — 2026-10-23

This bounded review observes source `dde759f18736e4ab094be5d2b40e43dab3483e35` and records exact input bytes/modes and selected primary-source identities in the [rights matrix](../.dk/specs/823-public-readiness/verification/rights-matrix.json). Its new `technical_review` record is separate from the original T005 proposal: the original packet hash, scope digest, source identity and approval fields remain unchanged. It does not refresh T006 authority. The settled Data Kinetic Corp holder, default Apache-2.0 policy, 45 exact MIT-0 paths and explicit dkav3 grant remain effective within their existing scope.

| Evidence and verified technical fact | Affected exposure | Missing authentic fact or proof |
|---|---|---|
| Digest-bound REUSE map and dkav3 schema; existing grants retained | Already granted dkify-owned/scoped material | No renewed grant requested; unchanged provenance and exact scope remain required |
| Attribution fixture and legacy contract provenance records identify other origins | Affected imports in source, selected distributions and proposed history | T019: complete affected-file inventory and actual ownership/submission authority/upstream terms; the dkav3 grant covers none of these merely by association |
| Transcript provenance describes real-session reductions with retained timestamps/counters | Repository fixtures and their proposed history; current Python payload definitions exclude repository tests | T019: authentic privacy, confidentiality and rights disposition, or approved and verified exclusion/history strategy; no wholly synthetic relabeling |
| Existing contribution/prior-license records are provenance leads | Affected current/historical contributions and distributions containing them | T019: authority or valid prior grant for each affected item; preserve grants and seek missing permission without relying on display authors |
| Apache wrapper, Elastic-2.0 Context Mode 1.0.169 lock, 140 non-wrapper packages; selected exact-version LICENSE and metadata checked | Actual optional runtime use, service integration or dependency redistribution | T019: actual use facts and applicable terms assessment; if redistributing, exact package/transitive notice obligations. No blanket source publication block arises merely from the optional future runtime |
| PyYAML 6.0.3 source LICENSE read from the lock-hash-verified archive | Redistribution of PyYAML itself, including a final image that contains it | Retain its copyright and permission notice in the actual dependency distribution; separately installed dependency source is not vendored into dkify |
| Pinned source recipe and build constraints; no final image inspected | Exact final image binaries proposed for public redistribution | T019: manifest/platform digests, actual component versions/SBOM, notices, modifications and fulfilled corresponding-source obligations. Source recipe publication is a separate exposure |
| Existing contribution/attribution files; SECURITY.md absent at this source identity | Public reporting/maintenance commitments and outside-human contributions | T014: actual monitored contact, responsible maintainers and approved human-contribution policy. T019 retains existing-contributor rights questions |
| Original inventory/packet observations preserved | Proposed refs, historical objects and hosted logs/artifacts/attachments | T017–T020: complete coverage and reviewed dispositions, refreshed at T029; this task performs no history or hosted clearance |

### Primary evidence and collection limits

The matrix records SHA-256 identities for the 25 declared source-input records (including the absent security-policy record) and six retained primary-source snapshots. The Context Mode archive passed the lock's SHA-512 integrity check before selected reads; its retained LICENSE digest is `92f11a867c41c9e575ccb978ff205ae2011c244a14aa3c576e914e537105caa0`. Its package metadata reports 1.0.169 / Elastic-2.0. The locked PyYAML 6.0.3 source archive passed its SHA-256 check; its retained LICENSE digest is `8d3928f9dc4490fd635707cb88eb26bd764102a7282954307d3e5167a577e8a4`.

These were passive public-source reads in memory, without archive extraction, installation or execution. Only selected license/notice filename variants and package metadata were retained privately. No Context Mode NOTICE was found at the three checked canonical names; this does not establish that embedded, differently named or transitive notices are absent. Neither full archive was retained, downloaded archive byte counts were not recorded, and no response byte cap was configured. Requests had a 60-second timeout and the collector a 600-second timeout. A later GNU guidance request failed with URLError. The private journal retains that failure and earlier collector failures; the six snapshots are partial collection evidence, not complete archive or runtime notice closure.

[Elastic License 2.0](https://www.elastic.co/licensing/elastic-license) limits substantial hosted/managed feature access, protects license functionality/notices, requires recipients to receive the terms and requires prominent notices for modified copies. Apply those conditions to the actual proposed use. The wrapper license and a lockfile cannot answer that factual question or clear all transitive packages.

The [Python licensing guidance](https://docs.python.org/3.14/license.html) describes PSF and incorporated-component terms, including retained notices and a summary of changes for derivative works; it expressly describes an incomplete incorporated-license list. The retrieved 3.14 documentation is guidance, not proof of the exact pinned image's Python patch level or components. [Debian policy](https://www.debian.org/doc/debian-policy/ch-docs.html#copyright-information) identifies package copyright/license records and referenced common-license texts; actual installed records and terms must be reviewed for the final image.

[Git's upstream COPYING](https://raw.githubusercontent.com/git/git/master/COPYING) supplies GPLv2 guidance on binary redistribution and corresponding-source alternatives. This mutable source does not prove the installed Git version's terms. For the selected image, bind its actual package copyright/version and source materials to the chosen compliant route; a general source link or SBOM alone is not fulfillment. Mere aggregation does not by itself relicense independently owned dkify material.

### Completion and remaining gates

T036 records technical evidence and precise unresolved findings. T019 remains blocked on authentic contributor/import/transcript authority, actual optional-use decisions and relevant final component/source proof; T020 still depends on it. Contact and human-contribution policy facts remain T014. Unresolved rights block the affected source/history, while optional runtime/image obligations apply to their actual exposure. Source definitions alone neither establish final-image closure nor create an unrelated blanket source blocker.

Focused existing regressions cover grant scope, retained schema/license bytes, package selection, optional dependency exclusion/lock integrity and image definition. Their private command, exit, stdout/stderr, JUnit and tool/source identity journal supports technical consistency only. Candidate review precedes the single authorized full task verification; the task-attempt record supplies that gate's actual outcome. No new distribution build, service use, image inspection or final publication approval is claimed by this review.
