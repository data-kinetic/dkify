# Repair and verification [NOLOG]

- Retain the brief atomically in a mode0600 local input sidecar before invoking children; restore it after process interruption. Legacy runs can supply --brief, but that does not authorize replay of unknown prior work.
- Refuse non-auto run IDs and malformed retained input. Preserve unknown legacy snapshots across repeated resumes.
- Derive established features only from successful, non-dry-run records. A failed specify that changes the branch or creates feature directories becomes blocked, stopping retries, loops and downstream phases.
- Canonical Goose calls with empty or whitespace-only arguments receive a nonempty fallback through --params. Preserve all nonempty arguments and installed recipes/extensions. No recipe/system/text flag combination is used.
- Both auto run and resume exit nonzero when blocked.

Focused verification: 118 tests passed, with5 optional runtime dependency skips.
Actual Goose1.50.0 renders complex arguments and reaches a controlled loopback
provider for both canonical and dynamic empty-argument calls, with result-path
instructions present. These startup tests use synthetic credentials and block
external HTTP egress. Full suite and extra CLI/interruption checks are pending.

Limits: the beta's macOS checkout, exact installed versions, old recipes and child
transcript were not available. The original no_result cause is not proven. No
missing result is fabricated or converted to success. Published rc7 bytes remain
unchanged; this repair needs a separately tested candidate before distribution.
