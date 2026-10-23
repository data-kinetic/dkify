---
id: "018"
title: "Document the beta first-run path and submit guided upgrade for review"
version: "1.0.0"
created: "2026-10-21"
updated: "2026-10-21"
status: "complete"
owner: "Nick King"
---

# Beta onboarding and guided-upgrade PR

Nick requested committing the current work and opening a PR to main, with clear getting-started documentation for beta users. This authorizes the PR; it does not request merging, changing repository visibility, publishing a release or upgrading the real machine/fleet.

## Plan

1. Add a first-run guide grounded in the current installer, CLI and scaffold: private access, prerequisites, installation effects, selected agent setup and trust, application gates, principle tags, first feature, dashboard and troubleshooting.
2. Make README the beta entry point, remove its stale version claim and distinguish structural checks from application gates. Preserve the four existing root planning drafts byte for byte and index their proposed status so they cannot be mistaken for installed policy or shipped behavior.
3. Validate local links and the documented workflow in an isolated home/project, run relevant existing scaffold/gate/memory tests, and preserve the completed feature's full-suite evidence. Commit all intended files and open a PR to main.

## Boundaries

Guided automatic activation retains the narrow measured support matrix in UPGRADING.md. Unknown legacy formats, user choices, hook trust, CI pins and memory repairs retain their documented review requirements. The separate public-readiness intent remains pending; beta documentation is not publication clearance.

## Completion evidence

The documentation checks passed: 48 local link destinations; 13 existing scaffold/gate/memory/catalog/skill tests; 12 dashboard tests; and an isolated setup/init, rendered Codex skills, application test gate, MEMHY, check, sync and dashboard smoke. Doctor correctly returned findings for the untrusted temporary Codex project, inherited lane models and absent CI (three warnings, zero errors); interactive hook approval was not simulated.

All four supplied draft SHA-256 hashes still match their initial bytes. No runtime/test source changed in this follow-up. The completed feature's full integration and timing evidence remains in [stage 6 verification](../specs/821-guided-upgrade/verification/stage6.md): 3,824 functional tests and 46 serial timing tests passed before these documentation changes.

Documentation and supplied drafts were committed as `2ce20e04` and pushed on `821-guided-upgrade`. [PR #828](https://github.com/data-kinetic/dkify/pull/828) targets `main` and includes the completed guided-upgrade build. No merge is claimed; hosted CI results remain visible on that PR. The preserved drafts retain their original Markdown hard-break/EOF whitespace; whitespace checks passed for the newly authored documentation.
