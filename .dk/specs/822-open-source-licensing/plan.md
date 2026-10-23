# Implementation plan: Explicit open-source licensing

**Feature**: `822-open-source-licensing` · **Date**: 2026-10-22

## Approach

Add canonical Apache-2.0 and MIT-0 texts, a NOTICE, a human-readable licensing guide, third-party/provenance notes and a REUSE.toml file map. Use exact paths for MIT-0 rather than licensing every shared asset by wildcard. Preserve existing third-party terms and describe pending rights decisions instead of manufacturing clearance. Use Data Kinetic Corp as supplied by the owner.

## Sequence

1. Inventory the shared assets and known imported material; record the owner's authority and outstanding publication questions.
2. Add licenses, scope map, contribution terms and provenance notes. Align package metadata, Context Mode wrapper metadata, container labels/build inputs and README/development links. Record the owner ruling in decisions.md and the licensing portion of intent 017 without marking publication clearance complete.
3. Verify exact scope and retained notices, distribution contents and build-context inputs; run the full configured test gate and timing checks.
4. Commit via the task loop, inspect the final diff and open a PR to main. No version bump, merge, release or visibility change.

## Decisions

- Repository default: Apache-2.0 for dkify-owned material; existing explicit third-party terms take precedence.
- Scoped starter assets: MIT-0, listed individually in REUSE.toml. Contract/data assets retain the default or their explicit provenance disposition.
- Combined package/image expression: Apache-2.0 AND MIT-0, not an alternative-license expression. External dependency and operating-system licenses remain separate.
- No new runtime/build/test dependency. Use stdlib TOML/ZIP/email inspection and existing pytest/build tooling. All validation artifacts remain temporary and unpublished.
- Contribution authorization is reviewed by maintainers; existing attribution remains separate from human rights certification.

## Evidence and tests

Primary sources: [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0.txt), [MIT-0](https://opensource.org/license/mit-0), [REUSE 3.3 file-map semantics](https://reuse.software/spec-3.3/), [Hatch metadata](https://hatch.pypa.io/1.16/config/metadata/), [DCO 1.1](https://developercertificate.org/).

Add a focused licensing regression for exact scaffold scope, package metadata/license-file closure, container build-context closure and optional dependency separation. Validate a temporary local build's contents without publishing artifacts. Existing image tests prove pinned build inputs. Then `dkify task verify T001` runs the configured full non-timing gate; timing tests run serially.

The first full run rejected the Context Mode lock's obsolete whole-file digest after its wrapper license changed. Update that digest with an additional byte-level proof that reverting only the root license recreates the original lock. Also include the declared license files in the actual-upgrade source fixture so the copied pyproject remains buildable. Add both consumers to T001 ownership before retrying; do not weaken dependency integrity or build requirements.

## Risks and boundaries

Prior metadata named MIT but supplied no license file. This change does not revoke any valid prior grant or relicense independent third-party content. Imported contracts, transcript-derived fixtures, reachable history and hosted artifacts need their own documented publication disposition under intent 017. A license PR is not publication clearance. Avoid modifying pinned contract bytes or generated agent surfaces.
