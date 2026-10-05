# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T002-B001 — worktree has no .dk/.venv; verified via the gates.yaml uv run invocation instead (Resolved)
- T003-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T004-B001 — worktree has no .dk/.venv; ran tests via the gates.yaml uv run invocation (Resolved)
- T004-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T005-B001 — worktree has no .dk/.venv; ran tests via the gates.yaml uv run invocation (Resolved)
- T005-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T007-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T006-B001 — worktree has no .dk/.venv; used the gates.yaml uv run invocation (Resolved)
- T006-B002 — two exact-equality stored-token assertions updated to expect null cache_read/cache_write (Resolved)
- T006-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T006-B002 — two exact-equality assertions on stored `tokens` (test_execution_worker billed_output, test_claude_thinking_tokens disjoint_tokens) broke once the record carried null `cache_read`/`cache_write`; updated both to expect the nulls. T009/T010 will fill them (Resolved)
- T008-B001 — worktree has no .dk/.venv; ran tests through the gates.yaml uv run invocation instead (Resolved)
- T008-B002 — leak-test fixture needed pinned tz-aware datetimes (to_dict requires datetimes; utc_now could collide with planted counts) (Resolved)
- T008-B002 — leak-test fixture first used string timestamps (Run.to_dict needs datetimes) and utc_now() could collide with planted digit counts; pinned tz-aware datetimes (Resolved)
- T021-B001 — push of f9dcd680 and the one #505 comment are operator-sign-off (stage-status ⏸); dispatch has no remote/gh access (Active)
