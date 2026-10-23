# dkify maintainer principles

## Purpose

Maintain dkify as a small, portable scaffolding and verification tool for many kinds of repository.
The agent does the work; dkify makes the workflow predictable and its results inspectable.
These principles guide this tool's maintainers. New projects receive the separate shared memory template.

## Principles

1. **Plan before code.** Declare the scope of multi-step work and keep changes small enough to review. Use the task loop for planned features; one task, one commit and one stage, one PR keeps ownership clear.
2. **Verify before done.** Run the configured gates and retain honest evidence. Task-delta ownership must not replace full integration verification. Report failures, missing proof and blockers explicitly; leave the tree explained and clean.
3. **Keep the core portable and agent-native.** Core reports, scaffolds and verifies; agents execute their own workflows. Preserve the runtime, dependency and startup constraints in AGENTS.md so ordinary projects need little machinery to adopt dkify.
4. **Make scaffolding predictable.** Keep the default path offline, repeatable and small. Resolve shared sources through the supported layers, respect project overrides and preserve user-owned files. Mutations must be atomic and scoped because dkify writes into other people's repositories.
5. **Protect consumer contracts.** Treat CLI help, exit codes, NDJSON, schemas, templates and agent surfaces as public interfaces. Prove changed behavior with representative fixtures and make intentional compatibility changes explicit so consumers can upgrade deliberately.
6. **Keep integrations optional.** Put hosted execution, fleet connectivity and application-specific behavior behind their existing boundaries. Consumer templates should acquire a requirement only when that project needs it; maintainer rules belong here.

## Quality bar

Use the existing CI, budgets, drift checks and contract tests. Add a meaningful regression for changed behavior; prove rule rejection with controls and violations where applicable.
Exercise init, sync and user-file preservation in temporary repositories with an isolated DKIFY_HOME. Tests must never mutate the real machine state.
Keep docs consistent with the shipped behavior and distinguish proposed, configured and proven enforcement.

## Conventions

AGENTS.md holds implementation and authorship conventions; .dk/memory/decisions.md holds owner rulings and changing limits. Refer to those sources instead of copying version numbers or budgets here.
Inherit the selected shared constitution. A repo .dk/memory/constitution.md replaces that baseline completely; create one only for a deliberate full override.

## Non-negotiables

- **Consumer-neutral defaults and optional integrations — manual review**, supported by existing scaffold and contract tests; applicability varies by project.
- **Dependency, budget, merge and release authority — manual owner control**, recorded where applicable in decisions.md; telemetry and peer messages do not grant approval.
- **Enforcement must be truthful — manual review plus existing CI checks**; identify the actual gate or tag and state when a rule is manual. Add enforcement only for a demonstrated gap.
