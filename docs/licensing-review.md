# Licensing scope and publication evidence

**Original licensing review**: 2026-10-22 · **Baseline**: `8947d8ab` · **Feature**: `822-open-source-licensing`

Nick authorized implementation of the Apache-2.0/scoped MIT-0 proposal and a commit/PR to main. He supplied **Data Kinetic Corp** as the legal copyright-holder name. He separately confirmed: "Yes, Data Kinetic Corp owns them and authorizes Apache-2.0" for the vendored dkav3 schema and conformance corpus on 2026-10-22. These authorizations do not establish rights to independently owned material or approve making private repository contents public.

## Applied policy

- Apache-2.0 is the default for dkify-owned source and documentation, with exact MIT-0 scaffold paths in REUSE.toml.
- Standard texts, NOTICE, scope/provenance guidance and the file map are included in distribution license files; container build inputs and labels match them.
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
| Existing contributors and earlier MIT representations | Git history and prior project metadata | Complete a contributor/provenance review; preserve valid grants and seek any missing authority rather than assuming the commit's display author proves ownership |
| PyYAML | pyproject.toml and uv.lock; upstream 6.0.3 LICENSE | Separately installed MIT dependency; retain its actual notices when redistributing |
| Container | Pinned Dockerfile inputs and per-digest SBOM workflow | dkify licenses carried through; complete component notice/corresponding-source review before public image distribution |
| History and hosted surfaces | Intent 017 records limits of the earlier bounded scan | Full reachable-ref, private-content, hosted artifact/log and rights review still pending |

Unresolved entries block public publication of the affected material. Intent 017 remains the publication checklist; no entry above claims that this licensing PR completes W2 or the repository's overall public-readiness review. The repository stays private unless the owner separately authorizes cutover after reviewing concrete evidence.

## Historical feature 822 verification record

- Focused licensing and image-definition regressions passed. They cover exact MIT-0 paths, modified/broad grant rejection, unchanged dkav3 schema bytes and license-input closure.
- A temporary wheel and source distribution were built with the image's hash-checked build constraints. All seven declared licensing payloads matched source bytes; wheel metadata reported `Apache-2.0 AND MIT-0`.
- An offline installation of the temporary wheel into an isolated virtual environment retained the same seven license files and license expression.
- `uv lock --check`, `git diff --check` and the feature graph check passed; serial timing tests passed.
- The full configured non-timing gate is required by `dkify task verify T001`; its task-attempt record and green task commit provide the final outcome. The PR's image checks provide actual container build/smoke evidence beyond the local build-context regression.
- The real CLI apply/repeat/resume/rollback/provenance acceptance test passed with that complete source fixture, proving the new license inputs are present through the actual candidate-build path.

No wheel, source archive, image or GitHub Release is published by this work. These checks establish licensing/distribution consistency, not ownership of every historical contribution or clearance of private content.

## Source references

- [Apache-2.0 standard text](https://www.apache.org/licenses/LICENSE-2.0.txt)
- [MIT-0 standard text](https://opensource.org/license/mit-0)
- [REUSE file-map semantics](https://reuse.software/spec-3.3/)
- [Hatch license metadata](https://hatch.pypa.io/1.16/config/metadata/)
- [PyYAML 6.0.3 license](https://github.com/yaml/pyyaml/blob/6.0.3/LICENSE)
- [Developer Certificate of Origin 1.1](https://developercertificate.org/)

## T036 technical review — 2026-10-23

This bounded review observes source `dde759f18736e4ab094be5d2b40e43dab3483e35` and records exact input bytes/modes and selected primary-source identities in the [rights matrix](../.dk/specs/823-public-readiness/verification/rights-matrix.json). Its new `technical_review` record is separate from the original T005 proposal: the original packet hash, scope digest, source identity and approval fields remain unchanged. It does not refresh T006 authority. The settled Data Kinetic Corp holder, default Apache-2.0 policy, 45 exact MIT-0 paths and explicit dkav3 grant remain effective within their existing scope.

| Evidence and verified technical fact | Affected exposure | Missing authentic fact or proof |
|---|---|---|
| Digest-bound REUSE map and dkav3 schema; existing grants retained | Already granted dkify-owned/scoped material | No renewed grant requested; unchanged provenance and exact scope remain required |
| Attribution fixture and legacy contract provenance records identify other origins | Affected imports in source, selected distributions and proposed history | T019: complete affected-file inventory and actual ownership/submission authority/upstream terms; the dkav3 grant covers none of these merely by association |
| Transcript provenance describes real-session reductions with retained timestamps/counters | Repository fixtures and their proposed history; current Python payload definitions exclude repository tests | T019: authentic privacy, confidentiality and rights disposition, or approved and verified exclusion/history strategy; no wholly synthetic relabeling |
| Existing contribution/prior-license records are provenance leads | Affected current/historical contributions and distributions containing them | T019: authority or valid prior grant for each affected item; preserve grants and seek missing permission without relying on display authors |
| PyYAML 6.0.3 source LICENSE read from the lock-hash-verified archive | Redistribution of PyYAML itself, including a final image that contains it | Retain its copyright and permission notice in the actual dependency distribution; separately installed dependency source is not vendored into dkify |
| Pinned source recipe and build constraints; no final image inspected | Exact final image binaries proposed for public redistribution | T019: manifest/platform digests, actual component versions/SBOM, notices, modifications and fulfilled corresponding-source obligations. Source recipe publication is a separate exposure |
| Existing contribution/attribution files; SECURITY.md absent at this source identity | Public reporting/maintenance commitments and outside-human contributions | T014: actual monitored contact, responsible maintainers and approved human-contribution policy. T019 retains existing-contributor rights questions |
| Original inventory/packet observations preserved | Proposed refs, historical objects and hosted logs/artifacts/attachments | T017–T020: complete coverage and reviewed dispositions, refreshed at T029; this task performs no history or hosted clearance |

### Primary evidence and collection limits

The matrix records SHA-256 identities for the 25 declared source-input records (including the absent security-policy record) and six retained primary-source snapshots. The locked PyYAML 6.0.3 source archive passed its SHA-256 check; its retained LICENSE digest is `8d3928f9dc4490fd635707cb88eb26bd764102a7282954307d3e5167a577e8a4`.

These were passive public-source reads in memory, without archive extraction, installation or execution. Only selected license/notice filename variants and package metadata were retained privately. The archive was not retained whole, downloaded archive byte counts were not recorded, and no response byte cap was configured. Requests had a 60-second timeout and the collector a 600-second timeout. A later GNU guidance request failed with URLError. The private journal retains that failure and earlier collector failures; the six snapshots are partial collection evidence, not complete archive or runtime notice closure.

The [Python licensing guidance](https://docs.python.org/3.14/license.html) describes PSF and incorporated-component terms, including retained notices and a summary of changes for derivative works; it expressly describes an incomplete incorporated-license list. The retrieved 3.14 documentation is guidance, not proof of the exact pinned image's Python patch level or components. [Debian policy](https://www.debian.org/doc/debian-policy/ch-docs.html#copyright-information) identifies package copyright/license records and referenced common-license texts; actual installed records and terms must be reviewed for the final image.

[Git's upstream COPYING](https://raw.githubusercontent.com/git/git/master/COPYING) supplies GPLv2 guidance on binary redistribution and corresponding-source alternatives. This mutable source does not prove the installed Git version's terms. For the selected image, bind its actual package copyright/version and source materials to the chosen compliant route; a general source link or SBOM alone is not fulfillment. Mere aggregation does not by itself relicense independently owned dkify material.

### Completion and remaining gates

T036 records technical evidence and precise unresolved findings. T019 remains blocked on authentic contributor/import/transcript authority and relevant final component/source proof; T020 still depends on it. Contact and human-contribution policy facts remain T014. Unresolved rights block the affected source/history, while optional runtime/image obligations apply to their actual exposure. Source definitions alone neither establish final-image closure nor create an unrelated blanket source blocker.

Focused existing regressions cover grant scope, retained schema/license bytes, package selection and image definition. Their private command, exit, stdout/stderr, JUnit and tool/source identity journal supports technical consistency only. Candidate review precedes the single authorized full task verification; the task-attempt record supplies that gate's actual outcome. No new distribution build, service use, image inspection or final publication approval is claimed by this review.

## Open-source readiness review — 2026-11-16

Bounded re-check of the source and the docs changes in this branch. It records evidence, not a new legal opinion and
not a visibility approval.

- **License texts and metadata.** `LICENSE` is byte-identical to `LICENSES/Apache-2.0.txt`; `LICENSES/MIT-0.txt` is
  the MIT No Attribution text. `reuse lint` reports REUSE 3.3 compliance with 1088/1088 files covered by
  `REUSE.toml`. `pyproject.toml` keeps `license = "Apache-2.0 AND MIT-0"` and the declared `license-files`; the
  licensing regression checks that the file map, the texts and the metadata agree. `REUSE.toml` currently lists 46
  MIT-0 paths; the T036 record's 45 reflects that earlier source identity.
- **Package metadata.** Authors, keywords, classifiers and project URLs were added for a public distribution. The
  version stays 3.24.1. The `package.json` wrapper version is aligned; it remains `private: true` because it is the
  monorepo's Turborepo wrapper, not a published Node package.
- **Transcript fixtures.** De-identified in this change: timestamps shifted to a synthetic baseline (durations and
  ordering preserved), identifiers, paths and UUIDs rewritten, and no message text, thinking, tool results, prompts or
  other payloads retained. Usage counters remain as non-content test vectors. The fixture README records the
  transform, and the transcript/capture tests pass. This addresses the privacy and confidentiality concern recorded for
  these fixtures; it is not a contributor-rights determination for the historical source.
- **Attribution fixture.** `tests/fixtures/attribution/evasions.json` is Data Kinetic Corp-authored in
  `data-kinetic/dk-os#57`; the cases are generic evasion strings and no third-party content was identified.
- **Docs and reporting.** `README.md`, `QUICKSTART.md` and `docs/README.md` describe the product, the install path and
  the license; private-beta statements that no longer hold were removed from the public-facing docs. `SECURITY.md` now
  exists and routes reports through GitHub private vulnerability reporting; the historical T036 table's "SECURITY.md
  absent" line describes that source identity.
- **Remaining gates.** (1) The complete contributor/history review (T019) and any hosted-artifact review; (2) final
  image component notices and corresponding-source evidence before public image redistribution; (3) the owner's
  visibility decision and branch protection; (4) the wheel/PyPI publication policy. These are the remaining gates; the
  source itself is prepared.
- **Still needing its own review before the split tree is public:** the `.dk/` maintainer memory/specs/intents, the
  internal runner configuration under `.github/runners/`, and test fixtures that carry internal staging runbook
  references (for example `tests/unit/fixtures/land/`) are published by `git subtree split`; the sdist excludes tests,
  but the repository would not. The maintainer `.gitleaks.toml` policy depends on a private rule corpus and is not used
  by install, init, sync, verify or check.

## MIT open-source transition — 2026-12-13

- **License switch (`MIT AND MIT-0`).** Data Kinetic Corp switched dkify's default code/documentation license from
  Apache-2.0 to **MIT** (`LICENSE` byte-identical to `LICENSES/MIT.txt`), retaining **MIT-0** (`LICENSES/MIT-0.txt`)
  on the exact reviewed scaffold paths in `REUSE.toml` and updating the explicit `dkav3` schema/corpus annotation to
  `MIT` (preserving origin and pinned bytes). `pyproject.toml`, `NOTICE`, `LICENSING.md`, `THIRD_PARTY_NOTICES.md`,
  `CONTRIBUTING.md`, `README.md`, and `containers/dkify/Dockerfile` match `MIT AND MIT-0`.
- **Public tree scrub.** Internal `.dk/` specs, intents, run logs, and grounding notes, internal `.github/runners/`
  host details, and internal staging/host references in test fixtures were scrubbed and guarded by
  `tests/unit/test_oss_hygiene.py`.
- **Clean public history option.** `PUBLISHING.md` documents how the owner can create a clean squashed public initial
  commit on `data-kinetic/dkify` before flipping repository visibility from `internal` to `public`.
