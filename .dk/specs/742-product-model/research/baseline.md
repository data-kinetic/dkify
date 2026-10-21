# Baseline: 742-product-model

Measured 2026-10-20 before any code. Non-blank lines of `*.py` under `src/dkify`, the count `test_core_line_budget` makes.

| Where | Non-blank lines | `CORE_LINES` |
|---|---|---|
| this branch's head, with `origin/main` (v3.9.1 and after) merged at a85eb93a | 15,093 | 15,100 |
| `origin/main` | 15,093 | 15,100 |

That leaves 7 free lines. 3.9.1 added 18 over the 15,075 the plans used. This feature's budget is +6 (plan, Core budget), hard cap 8. Since 36690320, none of 739-feature-rename, 740-requirement-trace, 741-grounding-notes or 743-remote-gates has merged: all four are unmerged branches or open PRs (741 is draft #802), so none has added a line to `src/dkify` on main. 741 adds 0; 739 is net −7 so far.

Command bodies against the 9 KiB lint budget (9,216 bytes): `dk-specify.md` 2,741; `dk-plan.md` 3,809; `dk-tasks.md` 4,114; `dk-stage.md` 5,928; `dk-analyze.md` 5,719. The AGENTS block: see the line below.

Before any change these pass: `uv run --frozen pytest tests/unit/test_ground_model.py` (v3.9's model tests), and `tests/unit/test_skill_lint.py tests/unit/test_codex_guards.py tests/acceptance/test_dogfood.py`.

The AGENTS block is 5,129 bytes against 8,192.
