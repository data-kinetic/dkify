# Fix [NOLOG]

Explicit --model aliases select provider/model through flags. Optional `.dk/config.yaml`
`goose.provider` and `goose.model` select a project default; otherwise inherit the
active Goose environment/config. An unconfigured execution refuses before session
creation. Preview may show unresolved selection without executing. No global Goose
configuration is overwritten, no provider credential is copied into another provider.

Generated recipe activities no longer invoke slash commands. The auto recipe directs
its first tool call to the pipeline CLI. This removes self-recursion cues; LLM
compliance with operator instructions still requires real user-story acceptance.

Run records preserve resolved identity/source and the unique native session name.
Goose keeps native turns/tool output; dkify copies only usage counters, not raw
conversation content that may contain secrets. JSON metadata supplies usage when
available; absent usage remains null. Result payload persists for recovery evidence.

`agents plan` uses a preview placeholder and prints that no run is allocated.

Verification: 96 focused tests passed, including mandatory real Goose1.50 YAML
rendering and canonical/dynamic headless startup against an isolated loopback
synthetic provider. After hardening configuration precedence/type validation,
13 feedback regressions passed. Real startup now sets synthetic selection before
building argv: inheriting this machine's active OpenRouter config correctly exposed
that the earlier fixture overrode environment only after invocation construction.

Actual Goose1.50 controlled completion additionally passed: JSON yielded 10 input
and 4 output tokens plus an assistant turn, and the run's native session name
matched exactly one real Goose sessions.db record. Fourteen feedback tests pass.
Recipe banners preceding JSON are handled. No paid provider requests were made.
