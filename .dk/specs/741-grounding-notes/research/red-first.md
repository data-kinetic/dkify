# Red-first runs: 741-grounding-notes

## T007: the guidance tests

Command, against 36690320 plus T001 (the bodies, templates and Codex rules unchanged):

```
uv run --frozen pytest -rx tests/unit/test_ground_guidance.py tests/unit/test_codex_guards.py tests/unit/test_skill_lint.py
uv run --frozen pytest --runxfail tests/unit/test_ground_guidance.py tests/unit/test_codex_guards.py -k "bodies_read or ground_status"
```

Result: 2 xfailed, the rest pass. Each marker is `xfail(strict=True, raises=AssertionError, reason="red until T008: …")`.
- `test_planning_bodies_read_and_write_the_notes` fails with `AssertionError`: `dk-specify` lacks all six needles (`dkify --json ground status`, `.dk/ground/<area>.md`, `dkify path templates/ground.md`, `stale`, `unverifiable`, `exit 3`).
- `test_codex_allows_ground_status` fails with `AssertionError`: the rendered rules hold neither `["dkify", "ground", "status"]` nor the `--json` form.

Passing at that point, unmarked, by design:
- `test_the_grounding_lint_catches_a_body_that_skips_the_notes`, the planted cases: a `/dk-specify` body without the status call and a `/dk-auto` commit step with `git add .dk/specs/<feature>/` alone are both reported, and a body that has everything is not;
- `test_a_note_written_before_a_plan_passes_the_plan_gate`, the control: with a feature branch and no `plan.md`, a `.dk/ground/` note passes while `src/a.py` is refused;
- `"ground": {"status"}` in the skill lint's `CLI` map and `.dk/ground/` in `KNOWN_DK_PREFIXES`, so T008's bodies pass the existing lint.

## T009: the grounding-cost tests

Command, against 36690320 plus T001 to T008 (`scripts/ground_cost.py` does not exist):

```
uv run --frozen pytest -rx tests/unit/test_ground_cost.py
uv run --frozen pytest --runxfail tests/unit/test_ground_cost.py
```

Result: 9 xfailed. Each marker is `xfail(strict=True, raises=ModuleNotFoundError, reason="red until T010: …")`. With `--runxfail` all nine fail the same way, inside the test and not at collection: `ModuleNotFoundError: No module named 'ground_cost'`, because each test imports the module with `importlib.import_module`. The fixtures (the temporary project, the copied transcripts) are built before that point, so a setup error would show as another exception and fail the gate.

Cases: the window from the first prompt to the first spec write, against `tests/fixtures/ground-usage/expected.json` (hand-computed); a subagent's `Write` and a shell heredoc each ending the window; each of the four reasons (`transcript-missing`, `prompt-not-found`, `spec-write-not-found`, `window-empty`) with tokens null and never 0; one record unless `--recompute`; and a canary string in every transcript text field that must not reach the record or the output.
