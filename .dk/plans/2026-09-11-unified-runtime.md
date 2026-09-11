# Unified runtime implementation

Approved parent program: Carbon feature 011, FR-002/004/009/012.

1. Make SQLite writes and reads authoritative; retain JSON as export and add explicit recovery diagnostics.
2. Reuse implement's outcome/gate handling in swarm; retain unsuccessful worktrees and never merge blocked work.
3. Add explicitly opted-in agent reviewer, preserving work on unavailability and avoiding activation of legacy inert settings.
4. Ingest validated triage intent/batches into the graph and add a conductor refinement route; intent never executes.
5. Run focused and combined regressions, commit each logical change with Dkify attribution, return commits to coordinator.

Schema owner: contracts_review adds reviewer_unavailable and lineage fields. Shared CLI registration stays with coordinator.

Completed implementation: SQLite authority and explicit recovery, shared implement/swarm cycle,
opt-in reviewer, global refinement certificates and explicit legacy adoption, triage import and
conductor refinement route. Focused suite initially passed 223 tests. Final combined and full
suite results are reported with the commits after verification finishes.
