# Feature specification: Explicit open-source licensing

**Feature**: `822-open-source-licensing` · **Created**: 2026-10-22
**Status**: Implementation and PR approved by Nick in this session.

## Outcome

dkify has an Apache-2.0 default license, an explicit MIT-0 list for reusable scaffold assets, consistent distribution metadata, and contribution/third-party guidance. Licensing does not authorize a repository visibility change, a release, or publication of uncleared material.

## Requirements

- FR-001: Include complete, unmodified standard license texts and notices naming Data Kinetic Corp, the copyright-holder name supplied by Nick.
- FR-002: Identify MIT-0 assets individually; all remaining dkify-owned implementation and documentation default to Apache-2.0. Preserve third-party notices and terms; do not represent this as an OR choice for the whole project.
- FR-003: Explain copied scaffold outputs, independently authored user code, override/plugin ownership, trademarks, existing MIT grants and incoming contributions.
- FR-004: Carry the combined license expression, notices and file map through source installation, package metadata and the optional container. Keep Context Mode's externally installed Elastic-2.0 dependency separate.
- FR-005: Record provenance and outstanding rights/privacy/publication checks honestly. Owner confirmation is needed before asserting rights to imported dkav3 material.
- FR-006: Prove the license mapping and distribution configuration, run the configured full gate, commit with project attribution, and open a PR to main. Do not merge or publish.

## Acceptance

- The default and scoped licenses are readable from a checkout and installed distribution; metadata expresses Apache-2.0 AND MIT-0.
- The MIT-0 list contains only reviewed scaffold assets and no contract/data files by broad inference.
- The container build context includes every referenced license input, and dependency terms remain unchanged.
- Public-readiness work remains pending where evidence is missing.

## Owner answers

- Nick approved the preceding Apache-2.0/scoped MIT-0 proposal and requested implementation, commit and PR.
- Copyright holder: **Data Kinetic Corp** (2026-10-22).
- Imported dkav3 schema/corpus rights: Nick explicitly confirmed Data Kinetic Corp owns them and authorizes Apache-2.0 on 2026-10-22. Record that authority and preserve source/digest provenance.
