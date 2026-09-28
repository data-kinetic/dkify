# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T001-B001 — worktree has no .dk/.venv; built a CI-equivalent uv venv in a temp dir to run the related tests (Resolved)
- T001-B002 — transient PyPI 503 on pytest-cov during install; retry succeeded (Resolved)
