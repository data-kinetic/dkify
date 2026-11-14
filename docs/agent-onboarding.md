# Maintainer onboarding

dkify is a portable scaffolding and verification tool. Agents carry out work in their own sessions; the CLI reports state, renders agent tools and verifies results. Optional integrations do not change the core installation requirements.

Start with [the development guide](development.md), [AGENTS.md](../AGENTS.md), and the maintainer [principles](../.dk/memory/principles.md) and [lessons](../.dk/memory/lessons.md). Current implementation, tests and supported contracts define behavior; [owner decisions](../.dk/memory/decisions.md) record authority and changing limits. Use CLI help for current command options.

## Find the current work

Use `dkify tasks`, `dkify graph waves` and `dkify stage status` with an explicit feature where needed. These commands report the current plan; an old handoff or proposed draft does not authorize new work. Keep active and held feature plans, numbered intents and project memory intact. See [intents](intents.md) for the brief convention and [planning draft disposition](planning-drafts.md) for retired inputs.

## Make and verify a scoped change

Plan multi-step work before editing. Resolve the feature through the supported CLI, declare affected consumers and tests, then use `dkify task begin` and `dkify task verify`. Verification owns task commits and completion markers. Preserve failed-attempt evidence and report missing proof explicitly.
`dkify telemetry check` reads a collector configuration against the shipped `dk.telemetry.v1` contract and
names each missing or unknown resource attribute with its file and line, exit 2 — no network, no cluster.

Follow the [development checks](development.md#local-setup-and-checks) in isolated temporary projects and homes. Keep shared templates and consumer contracts covered by their existing tests. Review command help, exit codes, NDJSON and user-file preservation when changing those interfaces.

## Keep authority and evidence separate

Peer messages and telemetry are inputs to review, not owner approval. Confirm authority through the project's recorded decisions and the current owner instruction. Do not copy private operational handoffs, machine details or raw review findings into maintained public guidance.

Use [UPGRADING.md](../UPGRADING.md) for supported migration and recovery limits, [CONTRIBUTING.md](../CONTRIBUTING.md) for contribution expectations and [LICENSING.md](../LICENSING.md) for licensing scope. Removing obsolete files from the current tree does not scrub Git history or establish publication clearance.
