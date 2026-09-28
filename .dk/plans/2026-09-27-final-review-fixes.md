# Combined final-review fix wave

Authorized by controller; BASE f75095f. No commits, staging, global configuration, network, or generated surface edits except .dk/gates.yaml for M2.

1. [x] Read findings and boundary constraints; add focused failing CLI and reporting regressions.
2. [x] Fix I1 root-option-aware pin command discovery and M1–M5 prose/gate/reporting issues without changing configuration or runtime policy.
3. [x] Run the frozen focused set with isolated update state, disabled refresh and signing; self-review and record exact RED/GREEN evidence and owned paths.

Deferred: full seed/contribution lifecycle coverage, command retirement proof provenance, real final worker/child loop coverage. Controller owns installed wheels, affected acceptance gates and scaffold-only staging.

Completed: product `0f0cd6d`, separate gate `4574217`, reviewed test-only expectation synchronization `3bb435d`, and dogfood `e93046e`. All six findings addressed. Frozen focused GREEN 75, adjacent GREEN 107, synchronized modules GREEN 27; final CI 5,982 passed with only the allowed DK048 exception. See the hygiene verification record for exact evidence and release limits.
