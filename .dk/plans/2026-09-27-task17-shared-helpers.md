# Task 17 implementation plan [NOLOG]

Approved scope: task-17-brief and controller amendments, baseline 64555bd.

1. Add concrete compatibility and failure tests; run on unchanged production code and record genuine RED separately from fixture errors.
2. Move lightweight loader to dkd_loader with compatibility reexports; extract standalone dkd redaction, fsutil, IDs, verdict validation, git primitives and task traversal. Retain documented adapters for row types, strictness, ID formats, git subprocess seams, graph scheduling and console output.
3. Run focused existing and new tests with isolated home/cache, disabled refresh/signing and no inherited PYTHONPATH. Verify selected helpers in a standalone stdlib/PyYAML subprocess. Review changes and write exact task-17-report.md for controller integration gates.

No generated-state edits, global configuration, providers, network, staging or commits. Owner deletions and untracked DK-OS plan are untouched. Production scoped rollback remains unchanged; deprecated non-None rollback refuses without mutations.
