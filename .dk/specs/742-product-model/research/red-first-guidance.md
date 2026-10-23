# Red-first run: the guidance tests (T011)

Command, on v3.9.1 plus T001 to T020 (the bodies, templates and Codex rules unchanged):

```
uv run --frozen pytest -rx tests/unit/test_skill_lint.py tests/unit/test_codex_guards.py
uv run --frozen pytest --runxfail tests/unit/test_skill_lint.py tests/unit/test_codex_guards.py -k model
```

Result: 2 xfailed, the rest pass. Each marker is `xfail(strict=True, raises=AssertionError, reason="red until T012: …")`.
- `test_the_bodies_make_the_model_part_of_every_feature` fails with `AssertionError: dk-model.md does not exist`: the command body is the first thing it requires.
- `test_codex_allows_model_show_but_not_render` fails with `AssertionError`: the rendered rules hold neither `["dkify", "model", "show"]` nor the `--json` form.

Passing now, unmarked:
- `test_the_model_lint_catches_a_body_that_skips_the_model`, the planted violation: a `/dk-specify` body without `dkify --json check`, and an empty `/dk-model`, are each named by `_model_gaps`, and a body that has what it needs (and a body the model does not touch) is not;
- the skill lint's own tests, with `"ground": {"status"}` and `"model": {"init", "render", "show"}` in its `CLI` map and `.dk/ground/` and `.dk/model/` in `KNOWN_DK_PREFIXES`, so T012's bodies pass the existing lint.
