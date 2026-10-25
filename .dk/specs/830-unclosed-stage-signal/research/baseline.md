# Baseline (T001), measured on 9c428cb5 (worktree HEAD) on 2026-10-25

## Core size
`find src/dkify -name '*.py' -exec cat {} + | grep -c '[^[:space:]]'` = **18397** non-blank lines.

## Existing suites
`uv run --frozen pytest tests/unit/test_stage.py tests/unit/test_stage_contract.py tests/unit/test_stage_evidence.py tests/acceptance/test_tasks_graph_stage.py tests/acceptance/test_hooks.py tests/unit/test_skill_lint.py -q` — exit 0, all passed (207 dots in the -q output).

## Reproduction
`research/repro_824.py` copied to `tests/acceptance/test_repro_824.py`, run with `uv run --frozen pytest -rA tests/acceptance/test_repro_824.py`: **2 failed** (`test_stage_status_names_a_stage_whose_tasks_all_landed_but_never_closed`, `test_the_session_brief_names_it_too`), as `research/repro-824.log` shows. The copy was deleted by exact name; `git status` shows no trace of it.

## Rendered skill sizes (UTF-8 bytes; `render.for_agent(body, agent)`, and `render.skill()` including frontmatter)
| skill | agent | body | with frontmatter |
|---|---|---|---|
| dk-stage | claude | 5876 | 6228 |
| dk-stage | codex | 5876 | 6115 |
| dk-build | claude | 7839 | 8181 |
| dk-build | codex | 8590 | 8861 |

Limit in T006: 9 KiB = 9216 bytes per rendered body. Tightest: dk-build codex body, 8590 (626 bytes of headroom).

## `dkify hook brief` wall time (10 runs each, median, `time.perf_counter` around the subprocess, fixture built like the `project` fixture of `tests/acceptance/test_tasks_graph_stage.py`, on branch `001-demo`, T002 done on a merged commit, in a scratch dir)
| case | median | min | max |
|---|---|---|---|
| without candidate (pointer Stage 1) | 23.6 ms | 23.2 ms | 25.7 ms |
| with candidate (pointer Stage 2, Stage 1 all landed and not closed) | 23.5 ms | 23.2 ms | 26.4 ms |

On main the brief reads no task state in either case, so the two are equal within noise. T005 and T008 compare against these.
