# Baseline for 836-notice-and-bun-tsc (T001)

## 1. Core line count

\`find src/dkify -name "*.py" -exec cat {} + | grep -c "[^[:space:]]"\` = **18397**

## 2. Test files

- `grep -rln declared_files tests/`: no matches. The declared-files parse tests live in `tests/unit/test_graph.py` (e.g. `test_backticked_path_with_spaces_is_a_file_and_a_rejected_span_is_reported`, line 165); they use the `rejected` list.
- `grep -rln node_runner tests/`: no matches.
- `grep -rln "exec tsc" tests/`: `tests/unit/test_gates.py` (`test_node_preset_uses_detected_runner_and_tsconfig`, line 45).
- `uv run --frozen pytest tests/unit/test_graph.py tests/unit/test_gates.py -q`: all pass (46 tests, no failures).

## 3. declared_files today and 4. node preset tsc gate

```
'Do x — `NOTICE`' ('Do x', []) rejected= []
'Do x — `./NOTICE`' ('Do x', []) rejected= ['./NOTICE']
'Do x — `./src/a.py`' ('Do x', []) rejected= ['./src/a.py']
bun ['bun run --if-present lint', 'bun exec tsc --noEmit', 'bun test']
pnpm ['pnpm run --if-present lint', 'pnpm exec tsc --noEmit', 'pnpm test']
yarn ['yarn run --if-present lint', 'yarn exec tsc --noEmit', 'yarn test']
npm ['npm run --if-present lint', 'npm exec tsc --noEmit', 'npm test']
```

Source: `tasks.BARE_FILES` (tasks.py:38) has no NOTICE; `looks_like_path` (tasks.py:102) does not strip `./`; `gates.preset` (gates.py:162) emits `{runner} exec tsc --noEmit` for every runner.
