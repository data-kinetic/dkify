# Preserve structured reports independently of final prose

Codex's `-o` output now goes to `codex-last-message.txt` in the attempt directory. The explicit `result.json` handoff remains the authoritative channel, and final prose is never interpreted as completion. The adapter no longer advertises the final-message facility as a native structured result file. Explicit output-schema behavior is unchanged.

A real subprocess regression writes a partial task and structured blocked report, then performs the same unconditional `-o` write as Codex. The original argv reproduces `no_result` and removal of the partial artifact; the corrected argv preserves the JSON, records deferred work with a commit, and leaves the task unticked. A companion prose-only case cannot report successful completion. Original pilot records are not rewritten.

Verification: `PYTHONPATH=src pytest -q tests/test_agent_runtime.py tests/test_implement_engine.py tests/test_reviewer.py --basetemp=/var/tmp/dkify-codex-handoff-tests` passed 136 tests. Restoring the old output path fails the blocked-report regression (1 failed / 1 passed); the fix passes both new cases. A fresh real Codex pilot retry remains the separate live acceptance step.
