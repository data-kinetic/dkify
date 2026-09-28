# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T038-B001 — Red tests would fail the full-suite pytest gate; carried as xfail(strict=True, raises=AssertionError) per repo precedent (test_doctor_config, test_auto_pipeline). T041 removes the #483 marker; T042+T043 remove the #484 marker. (Resolved)
- T038-B002 — .dk/.venv is absent in this worktree and in s4; ran tests with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (Resolved)
