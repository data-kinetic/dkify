# CLI cannot submit a published implementation or explicit retry [NOLOG]

Installed rc6 runs submit omitted featureId entirely, while Carbon's implementation
dispatch requires a published feature/task sequence. It also exposed no parentRunId,
so retries could not preserve explicit lineage. Browser and raw API acceptance
included these fields and did not exercise the CLI boundary.

Add explicit --feature and --parent-run. Require a feature for implementation;
consume the parent's server-derived retry action and preserve project/repository/
feature/task/command/source identity. Retry must not become a continuation.
Verify actual CLI parsing, refusal controls and local HTTP payloads; use existing
Carbon contract harness where practical. Preserve rc6 artifacts; no version or tag
publication in this source fix.
