# Bounded fix

Require exact dk.review command and matching run identity, file/sentinel result, gate_failed/okfalse envelope, clean exit0/no run error. Validate complete verdict; only approvedfalse becomes reviewer_rejected. Contradictory approvals, malformed payloads, nonzero/timeout and wrong identity/channel remain unavailable. Existing snapshot guard still refuses reviewer edits. Regression exercises real parsing plus task rollback and preservation of unrelated tracked/untracked work. No package version change here; release integration owns next candidate.
