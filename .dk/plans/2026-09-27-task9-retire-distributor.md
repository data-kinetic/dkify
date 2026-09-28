# Task 9 — retire legacy distributor [NOLOG]

Authorized by the hygiene-batch Task 9 brief and controller handoff.

1. Add focused retirement tests and record RED on Task 8.
2. Implement no-follow inventory, verified durable backups, source revalidation and blocking reporting; wire retirement and exact make/gitignore contributions into upgrade.
3. Cover historical fixture convergence, links/races/failures, and real no-bootstrap CLI execution; replace obsolete vendoring tests.
4. Audit preview golden differences, run focused gates and self-review; report evidence for controller review. No commits, live generated state, fixture archives or frozen contracts change.

Completed implementation and focused verification; evidence and self-review are in `.dk/plans/evidence/2026-09-26-hygiene-batch/task-9-report.md`. Controller owns independent review, commit and Group 3 gates.

## Fix round 1 — descriptor-bound validation

1. Reproduce the review's parent-directory swap against accepted candidate 4b4a543 and record RED.
2. Bind state checks to the same directory descriptor used for unlink/copy; retain ancestry and directory identity guards.
3. Run the actual-swap regression and nearby safety tests, then record self-review/evidence for controller staging. No broad rewrite or full CI.
