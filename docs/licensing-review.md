# Licensing scope and publication evidence

**Reviewed**: 2026-10-22 · **Baseline**: `8947d8ab` · **Feature**: `822-open-source-licensing`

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

## Verification record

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
