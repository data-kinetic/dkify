# Build plan — 005-v39-prelaunch-consolidation

From `/dk-analyze --for-build` (2026-10-18). Advice the build lead checks against reality; `tasks.md` is the contract. Gates: `pytest` (`uv run pytest -n auto -m "not timing" -x`), the repo's only gate. Swarm `max_workers = 4`. Jev not configured (`gates.plugins = []`).

## Stage 1 — T001-T003 (serial)

| Wave | Tasks | Strategy | Lane → fallback | Review |
|---|---|---|---|---|
| 1 | T001 | self (a merge: needs this session's context) | mid → premium | yes: hotspot `tags.py`, budget test |
| 2 | T002 | lane | mid → premium | yes: critical path, touches `paths.py`/`scaffold.py` (largest blast radius) |
| 3 | T003 | lane | mid → premium | — |

- **Hotspots:** `paths.py` (every command), `scaffold.py` (init/sync/setup), `capabilities.toml` (ledger test fails on any removed test it names).
- **Risks:** T002's 3.x detection must keep the #608 guard (A6). Run `test_capabilities.py` after deleting tests.

## Stage 2 — T004-T009, T018, T019 (parallel)

`graph waves` serialises by shared files: wave A = T004, T005, T006, T008 (independent); wave B = T007, T009, T018, T019.

| Task | Lane → fallback | Review | Notes |
|---|---|---|---|
| T004 | mid → premium | — | doctor drift message must not advise `dkify sync` for a refused file |
| T005 | premium | yes (concurrency, 3.0 protocol compat) | pop `DK_GATE_SLOT_PID` in test fixtures; the suite itself runs as a gate |
| T006 | mid → premium | yes (hook budget) | profile #716 first (A11); keep full reads where semantics need history |
| T007 | mid → premium | — | `DK_CHANGED_FILES`, not a payload key (A5) |
| T008 | mid → premium | — | `--stage` bare = current; `**PR**: #7` fallback with no origin must hold |
| T009 | mid → premium | — | offline tests only (socket guard) |
| T018 | mid → premium | yes (fetch path) | rewrite `test_cold_cache_keeps_renders_and_reports` |
| T019 | mid → premium | yes (critical path to Stage 3) | dk-build.md near the 9 KB cap (A12) |

## Stage 3 — T010-T013, T020

| Wave | Tasks | Strategy | Lane |
|---|---|---|---|
| 1 | T010, T012 | swarm (2) | mid; T012 premium |
| 2 | T011, T020 | swarm (2) | mid |
| 3 | T013 | lane | mid → premium |

- **Review:** T012 (largest move; seam test, no module-level `report`/`yaml` import), T013 (template strings the tests pin).
- After T020: post the contract sha on dkify#738.

## Stage 4 — T014-T017 (serial)

T014 → T016 (parallel-safe with T014, different files) → T015 → T017. T016 premium with review (worktree, `--apply` against the lead's open attempt). T017 fast.

## Order and earliest slice

Stage 1 → 2 → 3 → 4 as staged; the first runnable end-to-end slice for Track B is Stage 3 (usage export + contracts + dashboard reading `ops_dir/benchmarks.json`).

## Risks needing a person

- A9: setup's purge deletes a live 3.0 CLI's state (owner chose delete).
- A14: jev must read `DK_CHANGED_FILES` and `jev--v0.2.3` must be tagged — dk-harnesses owner.
- Joint E2E depends on Track B's "DK-OS LOCAL DOCKER READY" comment; post-launch endpoints (`/v1/heals`, `/v1/constitution`) are out of 018's launch scope.
