# Red-first run: the line rule (T002)

Command, against 07e8476b plus T001 (`src/` unchanged):

```
uv run --frozen pytest -rx tests/unit/test_feature_rename.py
```

Result: all 24 cases of `test_line_rule_table` are XFAIL, each with the failure `AttributeError`: `module 'dkify.features' has no attribute '_classify'`. The marker is `xfail(strict=True, raises=AttributeError, reason="red until T006: …")`, so an import error or a typo fails the gate instead of passing as red, and a case that starts passing fails it until T006 removes the marker.

The table covers the eight lines of research R3, the first-line title, the `**Feature**:` value with the `**Branch**:` value kept, dkify's JSON value and path, a fenced path, a longer name, four fixture paths, and the test, docs and code groups.
