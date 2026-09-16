# User feedback regression investigation

Review issues #121–134 against rc8/main. Preserve standalone operation, explicit model choices, incomplete run evidence, and published artifacts.

## Plan

1. Reproduce missing clarification boundaries and unsafe resume; make the ledger and feature memory retain the question and require explicit resolution evidence.
2. Reconcile Goose model/provider configuration, recipe delegation, transcript evidence and non-mutating plan preview.
3. Correct canonical autonomous clarification, feature provenance and memory instructions; clarify auth/adoption branding without changing existing credentials.
4. Run focused runtime, CLI, template and installed-artifact checks, record remaining live acceptance, and prepare reviewable changes.

## Confirmed causes

- Auto constructs blocked PhaseOutcome without summary/blockers and closes its parent with empty result/blockers.
- Resume considers any historical done child sufficient and passes no previous blocked result to the next clarification attempt.
- Clarify's canonical body requests interactive answers even when explicitly invoked by autonomous pipeline.

User has authorized fixing these regressions. This investigation follows the significant-bug documentation path.
