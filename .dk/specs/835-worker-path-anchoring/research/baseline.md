# Baseline for 835-worker-path-anchoring (T001)

Measured on this head, 2026-10-26, in the worktree `.claude/worktrees/835-worker-paths`.

## 1. Core size

`find src/dkify -name '*.py' -exec cat {} + | grep -c '[^[:space:]]'` prints **18534** non-blank Python lines.

## 2. Existing suites

`uv run --frozen pytest tests/unit/test_wave_guard.py tests/acceptance/test_swarm.py tests/unit/test_skill_lint.py -q`
passes: 176 tests (72 + 72 + 32 dots), none failed or skipped.

## 3. Rendered body sizes (UTF-8 bytes)

Rendered with `dkify.render.for_agent(split_frontmatter(source)[1], agent)`, the body only, as
`tests/unit/test_wave_guidance.py` does.

| Body | claude | codex |
|---|---|---|
| `dk-worker` (`src/dkify/share/agents/dk-worker.md`) | 2348 | 2348 |
| `dk-swarm` (`src/dkify/share/commands/dk-swarm.md`) | 7582 | 7935 |

The 9,216-byte cap leaves 1,281 bytes of headroom on the largest (`dk-swarm`, codex).

## 4. Wave guard block message today

Setup: `make_repo(tmp_path, TWO_WAVES)` and `wave(repo)` from `tests/unit/test_wave_guard.py` (a prepared wave 1 in
which T001 declares `a.py`). A hand-made PreToolUse payload went to `python -m dkify hook plan-gate`:
`{"cwd": <lead checkout>, "session_id": "s1", "tool_name": "Edit", "tool_input": {"file_path": "a.py"}}`
(a relative path). Exit code **2**. Stderr, verbatim:

```
BLOCKED by dkify swarm guard: a.py is declared by T001 of swarm run 20261026T130807-28f1ac (wave 1), which is in flight; a lead edit here conflicts at merge. Wait for `dkify swarm merge --run 20261026T130807-28f1ac`; to take the task back, `dkify swarm report --run 20261026T130807-28f1ac --task T001 --outcome abandoned`, then merge or `dkify swarm abort --run 20261026T130807-28f1ac`.
```

The message does not give the worker's worktree path and does not say that a relative path resolves against the
lead's checkout. The same payload with the undeclared relative path `src/a.py` exits 0 with empty stderr.
