# Task 8 — central dkd runtime [NOLOG]

Authorized by the controller's Task 8 brief and approved hygiene plan.
1. Characterize central publication, package-only loading, and no-install CLI paths with failing tests.
2. Implement fingerprinted immutable runtime generations with flock and atomic symlink publication; migrate execution, schema, doctor and init callers.
3. Verify focused runtime/caller tests and historical-loader regression order; extend installed-wheel acceptance for controller execution.
4. Review diff and report evidence and outstanding integration risks without committing or changing generated state.

## Review fix round 1

1. Reproduce copied-venv selection using real interpreter/build/probe children and an offline dependency installation fake.
2. Record selected executable separately from its normalized base interpreter; compare child provenance against the base while retaining ABI and selected-path invalidation.
3. Run runtime/caller tests, record exact RED/GREEN in Task8 report; controller commits and handles exact-wheel acceptance.

## Review fix round 2

1. Inspect exact installed-wheel expected/probed identities, keeping diagnostic runtime in an isolated temporary root.
2. Reproduce the confirmed provenance mismatch with a symlinked-home regression before fixing path normalization.
3. Run focused safety tests and report exact diagnostics and RED/GREEN; controller handles commit and exact-wheel acceptance.
