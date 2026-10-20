# Baseline: 741-grounding-notes

Measured 2026-10-20 before any change. Non-blank lines of `*.py` under `src/dkify`, the count `test_core_line_budget` makes.

| Where | Non-blank lines | `CORE_LINES` |
|---|---|---|
| this branch's head (c3d2be64, with `origin/main` 36690320 merged) | 15,075 | 15,100 |
| `origin/main` (36690320) | 15,075 | 15,100 |

25 lines were free for the whole 739 to 743 stack. This feature adds 0.

Command bodies against the 9 KiB lint budget (`MAX_BYTES = 9 * 1024` in `tests/unit/test_skill_lint.py`):

| Body | Bytes |
|---|---|
| `dk-specify.md` | 2,741 |
| `dk-plan.md` | 3,809 |
| `dk-auto.md` | 4,474 |

`uv run --frozen pytest tests/unit/test_ground_model.py tests/unit/test_skill_lint.py tests/unit/test_codex_guards.py tests/acceptance/test_budgets.py::test_core_line_budget -q` passes before any change (all dots, no failure).

`dkify ground status` on this repository: `no .dk/ground/: nothing to check`, exit 3 (no notes).
