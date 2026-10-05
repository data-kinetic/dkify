# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T014-B001 — .dk/.venv absent in worktree; used the gate's `uv run --extra dev` interpreter instead (Resolved)

## T014-B002 — Engine launched with SIGINT ignored; 8 signal tests failed the gate (2026-09-28)
**Workaround**: the first S2 launch went through `nohup … &`, which sets SIGINT to ignored; every gate subprocess inherited it, so `tests/dkd/test_sigint_bookkeeping.py`, `test_auto_orphan` signal cases, `test_distributor` passthrough and `test_arc_limits[SIGINT]` failed (reproduced with `trap '' INT`: 3 failed vs 13 passed). T014's retained attempt was re-gated in a normal shell (6848 passed, 60 skipped) and adopted.
**Status**: Resolved
**Affects**: T014

## T015-B001 — Claude monthly spend limit reached (2026-09-28)
**Workaround**: none — headless `claude -p` returns 429 "You've hit your monthly spend limit".
**Status**: Resolved
**Status note**: Resolved 2026-09-28 20:20Z — the cap was raised; T015–T026 landed.
**Affects**: T015–T026 (Stage 2), and every later stage
**Unblocks when**: the monthly cap is raised at claude.ai/settings/usage (session limit resets 22:20 Europe/Paris). Resume at T015 per stage-status.md "Next action".
- T016-B001 — .dk/.venv absent in worktree; ran the gate's `uv run --extra dev` command instead (Resolved)
- T017-B001 — .dk/.venv absent; ran the gates.yaml pytest command instead (Resolved)
- T017-B001 — .dk/.venv absent in worktree; a bare `uv run --extra dev pytest` also fails collecting tests/dkd (distributor not installed) — ran the gate's own command from .dk/gates.yaml instead (Resolved)
- T018-B001 — .dk/.venv absent in worktree; ran the gates.yaml pytest command instead (Resolved)
- T019-B001 — .dk/.venv absent in worktree; ran the gates.yaml pytest command instead (Resolved)
- T020-B001 — .dk/.venv absent in worktree; ran the gates.yaml pytest command instead (Resolved)
- T021-B001 — .dk/.venv absent in worktree; ran the gates.yaml pytest command instead (Resolved)
- T022-B001 — .dk/.venv absent in worktree; ran the gates.yaml pytest command instead (Resolved)
- T022-B002 — dkify upgrade in a fresh worktree tombstones gitignored .dk/debug-sweep-config.json and adds .env.example; kept only the dk-stage manifest entries; goldens recaptured with only dk-stage diffs (Resolved)
- T022-B002 — `dkify upgrade` in a fresh worktree tombstones the gitignored `.dk/debug-sweep-config.json` and adds `.env.example`; kept only the seven dk-stage manifest entries, and recaptured the init/doctor/upgrade goldens (DKIFY_CAPTURE_GOLDEN=1) whose only diffs are those entries (Resolved)
- T024-B001 — .dk/.venv absent in worktree; ran dkify via the gate's uv run --extra dev install (Resolved)
- T024-B001 — .dk/.venv absent in worktree; ran `dkify feature verify` through the gate's `uv run --extra dev` install instead (Resolved)
- T025-B001 — .dk/.venv absent in worktree; checked the verb help through the gate's uv run --extra dev install (Resolved)
- T026-B001 — .dk/.venv absent; ran gates through uv run --extra dev (Resolved)
- T026-B002 — upgrade --check drift from gitignored .env.example (also on origin/main) (Resolved)
- T026-B001 — .dk/.venv absent in worktree; ran every gate command through the gates.yaml `uv run --extra dev` install (Resolved)
- T026-B002 — `dkify upgrade --check` reported `+ .env.example` drift on this branch AND on origin/main: `.gitignore` `.env.*` ignored the committed template, so no checkout had it. Added `!.env.example`, committed the value-free file, and dropped the fresh-worktree `.dk/debug-sweep-config.json` tombstone (as T022-B002); check now `Up to date.` (Resolved)
- T026-B002 follow-up (2026-10-05) — the `.env.example` / `!.env.example` change was moved to dkify #540 (DKOSPLAT-97), which carries the same change plus a CI guard; removed here to avoid a duplicate; `upgrade --check` drift on `.env.example` is fixed by #540, not by #507
