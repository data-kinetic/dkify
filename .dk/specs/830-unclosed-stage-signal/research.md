# Research: Unclosed stage signal

Line references are origin/main f87126ed (dkify 3.10.1), measured 2026-10-25.

## R0 — The incident reproduces on main

`research/repro_824.py` (the `project` fixture of `tests/acceptance/test_tasks_graph_stage.py`, Stage 1 = T001–T002 both landed, Stage 1 still ⏳, the pointer and the Next action moved to Stage 2), copied into the test tree, run and removed: `stage status --json` has no `unclosed` key (`assert [] == [1]`), and the brief is the feature line, the Next action and the principles line only (`research/repro-824.log`).

- `cmd_status` (`stage.py:261-299`) reports the pointer's stage, its rows, the dashboard glyphs, due items, build-plan gaps and unstaged ids; nothing compares an open stage's glyph with its rows' state.
- `brief` (`hooks.py:697-716`) reads only the `**Next action**` line of `stage-status.md`.
- The Stop hook holds a nudge when the current stage's listed rows are all ✅/⏸ (`nudge.py:295-298`), which covers only the pointer's stage and only through the glyphs.

## R1 — Which "landed"?

- `cmd_close` (`stage.py:355-375`) decides closability from `state.view`: a row is landed when its done attempt's commit is in HEAD; a ⏸ row needs a tag (`deferral_tag`), and an `operator-sign-off` one a filled `verification/<T>.md` (`signed_off`); then a `**Closed by**` line with CI success, or `--no-evidence` (`stage.py:377-380`).
- The checkbox is not the same thing: the fixture's T002 is landed and unticked, and T003 is done but off HEAD (`awaiting_merge`). So the signal uses close's rule, extracted into one function both call: `blocking(stage, rows, feature_dir) -> (problems, deferred)`.
- `stage close --stage N` already closes an earlier stage; the pointer then stays on the first later open stage (`stage.py:381-384`). No close change.

## R2 — Brief cost

- Measured in this checkout: `import dkify.hooks` ≈ 6.6 ms cumulative; `import dkify.state` adds ≈ 11 ms (runlog, tasks, graph); `state.view` itself 1–2 ms without an attempt log, plus one `git rev-list HEAD` when attempts name commits (it grows with history).
- Hook budget 80 ms (`HOOK_BUDGET_MS`, `hook_slow` incidents). So the brief parses `stage-status.md` first (`stage.py` imports only `emit`) and calls `state.view` only for a candidate: a non-✅ stage numbered below the pointer, or a non-✅ stage whose listed rows (`STAGE_ROW`, `stage.py:38`) are all ✅ or ⏸. The normal flow — earlier stages ✅, the current stage partly done — pays one regex pass over a small file.

## R3 — Guidance budgets

`dk-stage.md` is 6,224 bytes and `dk-build.md` 8,995 of the 9,216-byte lint cap (`tests/unit/test_skill_lint.py:16`). The `dk-build` change replaces words in its close bullet (`dk-build.md:46`) rather than adding a sentence.

## R4 — Core lines

18,397 of 20,000 on f87126ed. Estimate +20: `stage.py` (`blocking` extracted from `cmd_close`, about net +2; `unclosed` about +8; status lines +4), `hooks.py` brief (about +6).
