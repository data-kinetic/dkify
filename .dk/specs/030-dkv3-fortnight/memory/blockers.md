# Blockers & Workarounds

<!-- Append blockers encountered during implementation -->
- T001-B001 — worktree has no .dk/.venv; built a CI-equivalent uv venv in a temp dir to run the related tests (Resolved)
- T001-B002 — transient PyPI 503 on pytest-cov during install; retry succeeded (Resolved)

## T001-B003 — Claude session limit (429) stopped Stage 1 after T001 (2026-09-28)
**Workaround**: T001's first attempt failed the gate only on `tests/test_updater.py::test_real_wheel_install_promote_and_restore` while two gate suites ran concurrently (unrelated to its `ci.yml` diff). Its retained commit was re-gated alone — `6279 passed, 60 skipped in 253.42s`, exit 0 — and adopted with `dkify implement recover 2026-09-28T10-43-17Z-dk-implement-c857d0e97716 --adopt-commit T001`. The re-run attempt hit `api_error_status 429: You've hit your session limit · resets 3:50pm (Europe/Paris)` and changed nothing.
**Status**: Active
**Affects**: T002–T013
**Resume**: after 13:50Z, re-run the stage alone; never run two gate suites at once on this machine.
- T002-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv (Resolved)
- T003-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv (Resolved)
- T003-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv at /tmp/t003_orch (Resolved)
- T004-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv (Resolved)
- T004-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv at /tmp/t004_orch (Resolved)
- T005-B001 — no orchestrate venv in the task worktree; reused CI-equivalent uv venv /tmp/t004_orch (Resolved)
- T005-B002 — dk:verifying fallback required populate.py (outside the row's file list) so generated Verifying items are not silently dropped (Resolved)
- T005-B001 — no orchestrate venv in the task worktree; reused the CI-equivalent uv venv at /tmp/t004_orch (Resolved)
- T005-B002 — the `dk:verifying` fallback needed `populate.py` (not in the row's file list): `generate` emits `Verifying`, which `populate` silently dropped on a project without that state. Populate now resolves Verifying by `STATE_CANDIDATES` and falls back to the label; `require_writable` fails closed when neither the state nor the label exists (Resolved)
- T006-B001 — shared /tmp/t004_orch venv pointed at the removed T004 worktree; built /tmp/t006_orch (Resolved)
- T006-B002 — headings parser missed the trailing stage mark real stage-status.md uses; now split off so the ✅ fallback works (Resolved)
- T006-B001 — /tmp/t004_orch was an editable install of the removed T004 worktree (every orchestrate test failed to collect); built a fresh CI-equivalent uv venv at /tmp/t006_orch (Resolved)
- T006-B002 — real `stage-status.md` puts the mark LAST (`## Stage 1 — … ⏳`), which the headings regex left in the title and so never saw ✅; `_parse_stages` now splits a trailing mark off, so the mark-based closure fallback works on real files (Resolved)
- T007-B001 — no orchestrate venv in the task worktree; built /tmp/t007_orch (Resolved)
- T007-B002 — parents created in the same push had no id at plan time; Action.parent_ref resolved by the reconciler (actions.py, reconcile.py, diff.py outside the row's list) (Resolved)
- T007-B003 — nothing passed stage view / stage_items to build_plan; wired through cli.py push/sync/pull with --stage-items (Resolved)
- T007-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv at /tmp/t007_orch (Resolved)
- T007-B002 — one push could not parent stage items to a new epic, or tasks to new stage items: the plan is built before any id exists. `Action.parent_ref` names the parent by local_ref and `reconcile._execute` fills the id from the map at push time (push order epic → stages → tasks); `pull` now fetches `parent` so a linked item under the wrong parent is re-parented. Needed `actions.py`, `reconcile.py`, `diff.py` (`stage_diff`) outside the row's file list (Resolved)
- T007-B003 — nothing passed a stage view or `stage_items` to `build_plan`, so the planner change would have been inert: `plane-cli push|sync|pull` now call `load_stage_view()` and take `--stage-items create|link-only` (default `create`; the skill passes the config value, as with every other flag). `cli.py` is T008's file too — T008 adds verbs alongside, no overlap. test_sync.py's 4-item counts rose to 6 because its demo fixture has two stages (Resolved)
- T008-B001 — no orchestrate venv in the worktree; built /tmp/t008_orch (Resolved)
- T008-B002 — link exit 1 needed UnknownRefError in errors.py (outside the row's file list) (Resolved)
- T008-B003 — run/reconcile were prose only; code half is `ref --subject` and `reconcile --merged`, T011 rewrites dk-plane.md to call them (Resolved)
- T008-B001 — no orchestrate venv in the task worktree; built a CI-equivalent uv venv at /tmp/t008_orch (Resolved)
- T008-B002 — the contract's `link` exit 1 (unknown reference) had no error class: added `UnknownRefError` (exit 1) to `errors.py`, outside the row's file list, and the exit code to the orchestrate README (Resolved)
- T008-B003 — `/dk-plane run` and `reconcile` are skill prose, with no code behind "merged → Verifying". The code half landed here: `ref --subject` returns the `[<ref>] <subject>` PR title, and `reconcile --merged <item>` (repeatable; id, local ref or `<PROJECT>-<seq>`) moves an item to Verifying (or adds `dk:verifying`), drops `--in-flight-label` (default `dk:in-flight`), and goes through the Done guard. T011 rewrites the `dk-plane.md` run/reconcile prose to call them (Resolved)
- T009-B001 — no orchestrate venv in the task worktree; ran /tmp/t008_orch with PYTHONPATH pointing at this worktree (Resolved)
- T009-B002 — FR-017 names no source for declared cycles; chose plane.cycles in .dk/config.yaml; populate manifest has no parent field, so stage items are flat and push parents them (Resolved)
- T009-B001 — no orchestrate venv in the task worktree; ran /tmp/t008_orch with `PYTHONPATH=templates/scaffold-orchestrate` so this worktree's `plane` package is the one imported (verified via `plane.sync.generate.__file__`) (Resolved)
- T009-B002 — FR-017 names no source for "declared" cycles. The generator reads `plane.cycles` in `.dk/config.yaml` (`{key, name, start?, end?}`), emits them unassigned, and emits no `cycles` key otherwise. The populate manifest has no `parent` field, so generated stage items are flat (`<feature>-stage-<n>`, named `F · Stage <n> — <title>`, ✅ → Verifying); a review note says `plane-cli push` parents them as `stage:F/<n>`. The `delivery` *module* stays — it is not a cycle. T010/T011 may document `plane.cycles` (Resolved)
- T010-B001 — no .dk/.venv in worktree; built /tmp/t010_venv (Resolved)
- T010-B002 — upgrade's manifest.json diff was a gitignored-file worktree artifact; reverted, upgrade --check clean (Resolved)
- T010-B003 — 11 golden fixtures recaptured (config hash only) (Resolved)
- T010-B004 — doctor takes --stage-maps-to; T011 should pass it from dk-plane.md (Resolved)
