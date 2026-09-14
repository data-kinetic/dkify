# Explicit completed rejection misclassified as unavailable

Actual published rc6 ARC attempt5fed2efd produced a genuine Goose `dk.review` file result: schema dk.result.v1, okfalse, outcome gate_failed, score2/approvedfalse with complete blockers/nits. Retained transcript proves process exit0 and file channel. No operational gate failed: gate_failed is the reviewer envelope's semantic rejection. Author classification discarded the verdict because only done or private done-to-blocked normalization were supported, leaving draft work and reporting reviewer_unavailable.

Retained payload is tests/fixtures/reviewer-explicit-gate-failed.json; summary/run identity retained in sanitized form. This differs from the rc5 negative fixture (oktrue/done normalized to blocked).
