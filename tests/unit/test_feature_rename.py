"""The line rule of `dkify feature rename`: which matching line is rewritten, which is only listed, and in which group."""

from __future__ import annotations

import pytest

from dkify import features

OLD, NEW, NUM = "003-team-reports", "004-team-reports", "003"
DIR = f".dk/specs/{OLD}"
FENCE = "```"
PLAN_REF = f"See `{DIR}/plan.md` for the plan."
BARE_REF = f"see {DIR}/plan.md"

# (id, rel path, lines, index of the matching line, expected text, group, quoted path)
ROWS = [
    ("fixture-json-title", "tests/fixtures/reports/board-comment-rpc.json",
     ['  "title": "probe: board comment (feature 003)",'], 0,
     '  "title": "probe: board comment (feature 003)",', "fixtures", False),
    ("quickstart-command-in-a-fence", f"{DIR}/quickstart.md",
     ["Run it:", FENCE + "bash", 'board card create --title "probe: board comment (feature 003)"', FENCE], 2,
     'board card create --title "probe: board comment (feature 003)"', "docs", False),
    ("changelog-branch-record", f"{DIR}/memory/changelog.md",
     [f"- 2026-10-13 made the branch `feature/{OLD}`."], 0,
     f"- 2026-10-13 made the branch `feature/{OLD}`.", "docs", False),
    ("doc-path-in-a-code-span", "docs/notes.md", [PLAN_REF], 0,
     PLAN_REF.replace(OLD, NEW), "docs", False),
    ("apostrophe-is-not-a-quote", "docs/notes.md", [f"Anna's note: {DIR}/plan.md"], 0,
     f"Anna's note: {DIR.replace(OLD, NEW)}/plan.md", "docs", False),
    ("code-comment-path", "src/app.py", [f"# {BARE_REF}"], 0, f"# {BARE_REF.replace(OLD, NEW)}", "code", False),
    ("code-string-path", "src/app.py", [f'PLAN = "{DIR}/plan.md"'], 0, f'PLAN = "{DIR}/plan.md"', "code", True),
    ("test-string-path", "tests/test_x.py", [f"path = '{DIR}/tasks.md'"], 0, f"path = '{DIR}/tasks.md'", "tests", True),
    ("first-line-title", f"{DIR}/tasks.md", [f"# Tasks: {OLD}", "", "body"], 0, f"# Tasks: {NEW}", "docs", False),
    ("feature-value-keeps-the-branch-value", f"{DIR}/spec.md",
     ["# Feature specification: x", "", f"**Feature**: `{OLD}`   **Branch**: `{OLD}`"], 2,
     f"**Feature**: `{NEW}`   **Branch**: `{OLD}`", "docs", False),
    ("dkify-json-value", f"{DIR}/memory/auto.json", ["{", f'  "feature": "{OLD}",', "}"], 1,
     f'  "feature": "{NEW}",', "code", False),
    ("dkify-json-path", f"{DIR}/analysis.json", [f'  "location": "{DIR}/spec.md",'], 0,
     f'  "location": "{DIR}/spec.md",'.replace(OLD, NEW), "code", False),
    ("path-in-a-fence-is-quoted", "docs/run.md", [FENCE, f"cat {DIR}/plan.md", FENCE], 1,
     f"cat {DIR}/plan.md", "docs", True),
    ("longer-name-is-not-a-path-match", "src/app.py", [f"see {DIR}-extra/plan.md"], 0,
     f"see {DIR}-extra/plan.md", "code", False),
    ("fixtures-dir", "tests/fixtures/a.md", [BARE_REF], 0, BARE_REF, "fixtures", False),
    ("testdata-dir", "pkg/testdata/a.txt", [BARE_REF], 0, BARE_REF, "fixtures", False),
    ("snapshots-dir", "web/__snapshots__/a.js", [BARE_REF], 0, BARE_REF, "fixtures", False),
    ("snap-file", "web/x.snap", [BARE_REF], 0, BARE_REF, "fixtures", False),
    ("python-test", "tests/test_a.py", ["# feature 003 note"], 0, "# feature 003 note", "tests", False),
    ("go-test", "pkg/a_test.go", ["// Feature 003 note"], 0, "// Feature 003 note", "tests", False),
    ("ts-spec", "web/a.spec.ts", ["// feature 003 note"], 0, "// feature 003 note", "tests", False),
    ("txt-doc", "docs/a.txt", ["feature 003 note"], 0, "feature 003 note", "docs", False),
    ("readme", "README.md", ["feature 003 note"], 0, "feature 003 note", "docs", False),
    ("source", "src/a.py", ["# feature 003 note"], 0, "# feature 003 note", "code", False),
]


@pytest.mark.xfail(strict=True, raises=AttributeError, reason="red until T006: features._classify does not exist yet")
@pytest.mark.parametrize(("rel", "lines", "n", "fixed", "group", "quoted"), [r[1:] for r in ROWS], ids=[r[0] for r in ROWS])
def test_line_rule_table(rel: str, lines: list[str], n: int, fixed: str, group: str, quoted: bool) -> None:
    assert features._classify(rel, lines, n, OLD, NEW, NUM) == (fixed, group, quoted)
