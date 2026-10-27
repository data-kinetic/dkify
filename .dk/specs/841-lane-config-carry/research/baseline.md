# Baseline: 841-lane-config-carry (origin/main aac4d8c5, 2026-10-27)

- `src/dkify` non-blank Python lines: **18,542** (budget `CORE_LINES = 20000`).
- `uv run --frozen pytest -q -p no:cacheprovider tests/acceptance/test_swarm.py -x`: **passes** (27 tests, all dots).

## Reproduction on main

A scratch repo built with `make_repo` (`tests/acceptance/test_swarm.py`), its `.dk/config.local.toml` set to
`[gates] lane = ["ok"]`, `budget = 3`, `budget_timeout_s = 7`; `swarm prepare --task T001 --max-workers 1`;
then `dkify --json config get <key>` in the lead and in the lane worktree:

| key | lead (layer) | lane (layer) |
|---|---|---|
| `gates.lane` | `["ok"]` (local) | `[]` (packaged) |
| `gates.budget` | `3` (local) | `0` (packaged) |
| `gates.budget_timeout_s` | `7` (local) | `3600` (packaged) |

- The lane has no `.dk/config.local.toml` (`exists() == False`).
- `prepare` printed `verify_timeout_ms = 247000` for the lane (computed from the lead's config).
- The lane's own settings give `gates.verify_timeout_ms(cfg, gates.lane_gates(cfg, full)) = 600000` (the cap): the brief's timeout does not match what the lane runs.

Both halves of the issue (#846 `gates.lane`, #832 `gates.budget`) and the timeout mismatch reproduce on main.
Scripts: `~/.local/share/dk-chief-of-staff/scratch/dkify-rs/repro-841.py` and `lane-vt-841.py`.
