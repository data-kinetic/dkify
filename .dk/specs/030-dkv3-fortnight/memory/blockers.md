# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T038-B001 — Red tests would fail the full-suite pytest gate; carried as xfail(strict=True, raises=AssertionError) per repo precedent (test_doctor_config, test_auto_pipeline). T041 removes the #483 marker; T042+T043 remove the #484 marker. (Resolved)
- T038-B002 — .dk/.venv is absent in this worktree and in s4; ran tests with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (Resolved)

## T075-B001 — Live DK-OS staging recording needs a human-held credential (2026-09-28)
**Workaround**: none. T045 (recorder) and T046 (offline test that skips with a named reason) are code and run without it; T075 is deferred in `stage-status.md` with `verification/T075.md`.
**Status**: Active
**Affects**: T075; the live half of the T048 exit gate (stays an unchecked box, never reported as a pass)
**Unblocks when**: someone with a DK-OS staging enrollment holding `dkos:runs:write` runs `scripts/record-dkos-run-sync-live.py` and commits the redacted recording. Staging `/v1/capabilities` returned 404 unauthenticated on 2026-09-28 — re-check with auth first.

## T038-B003 — First attempt failed the gate on an unrelated, load-sensitive test; its plan edit was not preserved (2026-09-28)
**Workaround**: re-run (2026-09-28): the two reproductions from `bf43572` re-applied to the end of `tests/test_operational_sync.py` and the Follow-ups section written; the suite gate was left to the engine alone.
**Status**: Resolved
**Affects**: T038 (and therefore T039–T048)
**Detail**: the gate failed only `tests/test_updater.py::test_real_wheel_install_promote_and_restore` (6278 passed) while two gate suites ran concurrently; the same test failed in S1's concurrent run and passes alone and in 8 parallel copies. The retained attempt (`bf43572`) holds the two xfail(strict) reproductions but NOT the "Follow-ups (DKOSPLAT-75)" section in `.dk/plans/2026-09-28-480-dkos-run-sync.md`: `implement.PIPELINE_PATHS` lists `.dk/plans/`, so a gate_failed preserve drops a task's declared plan output. Adopting it would record T038 done with half its deliverable.
**Resume**: after the Claude session limit resets, run the stage alone (never two gate suites at once): `dkify implement run --agent claude --stage --headless -f 030-dkv3-fortnight`.
- T039-B001 — .dk/.venv absent in this worktree; ran pytest with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (same as T038-B002) (Resolved)
- T040-B001 — .dk/.venv absent in worktree; used main checkout's venv with PYTHONPATH=src (Resolved)
- T040-B001 — .dk/.venv absent in this worktree; ran pytest with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (same as T038-B002) (Resolved)
- T042-B001 — .dk/.venv absent in worktree; used main checkout's venv with PYTHONPATH=src (Resolved)
- T042-B002 — tests/test_check.py::test_upgrades_scan_scaffolded fails identically on HEAD 210d9be without this change (environmental, unrelated) (Resolved)
- T042-B001 — .dk/.venv absent in this worktree; ran pytest with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (same as T038-B002) (Resolved)
- T042-B002 — Full suite: `tests/test_check.py::test_upgrades_scan_scaffolded` fails (`upgrades scan` exits 2) — it fails identically on HEAD 210d9be without T042's change (checked in a detached worktree), so it is environmental and not caused by this task; 6768 other tests pass (Resolved — not a T042 blocker)
- T043-B001 — .dk/.venv absent in worktree; used main checkout venv with PYTHONPATH=src (Resolved)
- T043-B002 — test_check.py::test_upgrades_scan_scaffolded fails environmentally (same as T042-B002); 6769 others pass (Resolved)
- T043-B001 — .dk/.venv absent in this worktree; ran pytest with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (same as T038-B002) (Resolved)
- T043-B002 — Full suite: only `tests/test_check.py::test_upgrades_scan_scaffolded` fails, the same environmental failure as T042-B002; 6769 others pass (Resolved — not a T043 blocker)
- T044-B001 — .dk/.venv absent in worktree; used main dkify checkout venv with PYTHONPATH=src (Resolved)
- T044-B001 — .dk/.venv absent in this worktree; ran pytest with the main dkify checkout's .dk/.venv python and PYTHONPATH=src (same as T038-B002) (Resolved)
- T045-B001 — .dk/.venv absent; ran pytest with _dkv3/dkify/.dk/.venv and PYTHONPATH=src (Resolved)
- T045-B002 — DK-OS exposes no image SHA over the API; the recorder takes --image from the operator (Resolved)
- T045-B001 — .dk/.venv absent in this worktree, and the main dkify checkout's venv lacks rfc8785/jsonschema; ran pytest with `_dkv3/dkify/.dk/.venv` and PYTHONPATH=src (Resolved)
- T045-B002 — DK-OS reports no image SHA over its API (no version/build field in openapi.json), so the recorder takes `--image` from the operator, who reads it from the staging `api` pod (Resolved — by design, documented in the README)
- T046-B001 — .dk/.venv absent in worktree; used _dkv3/dkify/.dk/.venv with PYTHONPATH=src (Resolved)
- T046-B001 — .dk/.venv absent in this worktree; ran pytest with `_dkv3/dkify/.dk/.venv` and PYTHONPATH=src (same as T045-B001) (Resolved)
- T047-B001 — T012 (DKOSPLAT-60, unmerged on its own branch) creates the same '## Since 3.0.0rc4' section; used its identical header and intro so the merge conflict resolves by keeping both bullets (Resolved)
- T048-B001 — .dk/.venv absent in worktree; used _dkv3/dkify/.dk/.venv with PYTHONPATH=src (Resolved)
- T048-B002 — plan §9's 'recovery that skips superseded' control cannot affect the #484 test (no row exists); planted skipped-recovery for #484 and a superseded/discarded-blind recovery against the any-row test instead (Resolved)
- T048-B001 — .dk/.venv absent in this worktree; ran pytest with `_dkv3/dkify/.dk/.venv` and PYTHONPATH=src (same as T045-B001) (Resolved)
- T048-B002 — plan §9's control "a recovery pass that skips `superseded` makes the #484 test fail" cannot bite as written: the #484 run has no sync row at all. Planted instead: skipped recovery → the #484 test fails; recovery blind to superseded/discarded → the any-row test (now parametrized over both) fails. Recorded in plan-480 `## Exit gate` (Resolved)
