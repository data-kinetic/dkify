# Managed local execution lineage [NOLOG]

1. Pass an explicit, versioned managed-session context from fleet wrapper to child process, with repository/workspace/session and profile/org/origin binding; reject malformed or mismatched context before execution.
2. Apply context to normal implement parent and task records without overriding their own run IDs, parent lineage or kind. Capture source revision before dispatch.
3. Test fleet-child handoff, CLI validation and persisted parent/child identity on success/interruption; preserve standalone operation when context is absent.

## Delivery and validation

`dkify fleet run --org ORG --repository REPO --agent codex --profile dev --api-base ORIGIN -- dkify implement run --feature FEATURE --agent codex` now passes an opaque context key to the child. The wrapper owns its active SQLite record and removes it after the child exits. The child validates checkout, agent and configured telemetry destination binding before dispatch; no credential or destination is overwritten and no sink is enabled implicitly.

The feature batch applies repository/workspace/session/source identity to parent start, success and interruption writes and to its task invocations, preserving its own parent/run IDs and command/task kinds. Standalone invocation with no context is unchanged.

Validation: 81 existing/new engine, fleet-session and local-context tests passed; focused follow-up including CLI propagation and interrupted parent coverage passed 12 tests. These are source regression checks; live fleet/run readback remains a separate pilot gate.

Review follow-up preserves the initial parent Run object through final/interrupted writes, including start time, model, budget and unavailable usage. Fixed-clock regressions assert a six-minute interval. Managed task retries reserve checkout-local attempt ordinals atomically from existing evidence plus a durable counter; gaps after aborted dispatch are acceptable, and separate clones remain distinguished by unique run IDs. Historical records are never renumbered. Timing/context/attempt regressions: 13 passed.
