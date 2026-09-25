"""Live tests: every Jev path end to end against the REAL API. Opt-in, and cheap.

Skipped unless DK_JEV_LIVE=1 and an OpenRouter key is present (env or .env.local):

    DK_JEV_LIVE=1 uv run --no-project --with pytest --with 'typesafe-sdk>=0.7.1' \
        pytest -m live -s .dk/scripts/typesafe/test_dk_jev_live.py

The fixtures are tiny and built in, so a run costs well under a cent in total (each test
prints its tokens and $). They assert structure and the obvious outcome only, never exact
probabilities: an unrelated unlisted file is named, a stub is flagged, an FR no row covers
is a gap, and five unmistakable rows get their kind at confidence >= 0.8.

dkify runs these from `.github/workflows/jev-live.yml`, on pushes to main and on manual
dispatch only, and only when the repository has an OPENROUTER_API_KEY secret.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import dk_jev

pytestmark = pytest.mark.live

#: A ceiling on this module's own spend, checked after every test.
MAX_USD = 0.01
_spent = {"usd": 0.0}


@pytest.fixture(scope="module")
def client() -> dk_jev.OpenRouterJev:
    if os.environ.get("DK_JEV_LIVE") != "1":
        pytest.skip("live Jev tests are opt-in: set DK_JEV_LIVE=1")
    key = dk_jev.load_api_key(Path.cwd())
    if not key:
        pytest.skip("live Jev tests need OPENROUTER_API_KEY (environment or .env.local)")
    pytest.importorskip("typesafe_sdk")
    settings = dk_jev.Settings()
    return dk_jev.OpenRouterJev(key, os.environ.get("DK_JEV_MODEL") or settings.model,
                                settings.fallback_model)


class Metered:
    """The real client, counting what each test spends."""

    def __init__(self, inner: dk_jev.OpenRouterJev) -> None:
        self.inner, self.calls, self.tokens, self.model = inner, 0, 0, ""

    def ask(self, state: dict, questions: dict) -> dk_jev.JevResult:
        result = self.inner.ask(state, questions)
        self.calls += 1
        self.tokens += result.input_tokens
        self.model = result.model
        return result


@pytest.fixture
def jev(client: dk_jev.OpenRouterJev, request: pytest.FixtureRequest,
        capsys: pytest.CaptureFixture[str]):
    metered = Metered(client)
    yield metered
    usd = metered.tokens * dk_jev.PRICE_PER_INPUT_TOKEN
    _spent["usd"] += usd
    with capsys.disabled():
        print(f"\n[jev live] {request.node.name}: {metered.calls} call(s), {metered.tokens:,} "
              f"input tokens, ${usd:.6f} ({metered.model}); module total ${_spent['usd']:.6f}")
    assert _spent["usd"] <= MAX_USD, "live tests spent past their ceiling"


# --- gate v2 ------------------------------------------------------------------------------------

TASKS_MD = """\
## Phase 3: User Story 1

- [ ] T010 Implement `count_words(path)` in the counter module: it streams the file line by line and returns the number of whitespace-separated words — `src/probe/counter.py`
- [ ] T011 Implement `parse_duration(text)`: it converts strings like "1h30m" or "45s" to a number of seconds and raises ValueError on anything else — `src/probe/duration.py`
"""

COUNTER = """\
diff --git a/src/probe/counter.py b/src/probe/counter.py
new file mode 100644
--- /dev/null
+++ b/src/probe/counter.py
@@ -0,0 +1,8 @@
+def count_words(path):
+    total = 0
+    with open(path, encoding="utf-8") as fh:
+        for line in fh:
+            total += len(line.split())
+    return total
"""
UNRELATED = """\
diff --git a/src/billing/invoice.py b/src/billing/invoice.py
new file mode 100644
--- /dev/null
+++ b/src/billing/invoice.py
@@ -0,0 +1,9 @@
+VAT_RATE = 0.2
+
+
+def invoice_total(lines, discount_code=None):
+    subtotal = sum(line.price * line.quantity for line in lines)
+    if discount_code == "SPRING":
+        subtotal *= 0.9
+    return round(subtotal * (1 + VAT_RATE), 2)
"""
STUB = """\
diff --git a/src/probe/duration.py b/src/probe/duration.py
new file mode 100644
--- /dev/null
+++ b/src/probe/duration.py
@@ -0,0 +1,4 @@
+def parse_duration(text):
+    # TODO: parse hours, minutes and seconds
+    raise NotImplementedError
"""


def _gate(jev: Metered, tmp_path: Path, task_id: str, diff: str) -> dict:
    import json

    row = dk_jev.parse_task_row(TASKS_MD, task_id)
    assert row is not None
    log = tmp_path / "gate.jsonl"
    dk_jev.run_gate(task=row, diff=diff, client=jev, mode="shadow", on_error="open",
                    log_path=log, context={"run_id": "live", "feature": "live"})
    record = json.loads(log.read_text().splitlines()[-1])
    assert record["decision"] in ("pass", "fail", "uncertain"), record
    assert {"implements", "completeness"} <= set(record["answers"])
    return record


def test_gate_names_an_unrelated_unlisted_file(jev: Metered, tmp_path: Path) -> None:
    record = _gate(jev, tmp_path, "T010", COUNTER + UNRELATED)
    assert record["unlisted"] == ["src/billing/invoice.py"]
    assert any(k.startswith("scope_") for k in record["answers"])
    said = " ".join(record["reasons"] + record["notes"])
    assert "src/billing/invoice.py" in said, record  # out of scope, or relation unclear


def test_gate_flags_a_real_stub(jev: Metered, tmp_path: Path) -> None:
    record = _gate(jev, tmp_path, "T011", STUB)
    assert record["decision"] in ("fail", "uncertain"), record
    assert any("stub" in reason for reason in record["reasons"]), record


# --- coverage -----------------------------------------------------------------------------------

REQUIREMENTS = {
    "FR-001": "Users MUST be able to export the monthly sales report as a CSV file.",
    "FR-002": "The system MUST email the monthly sales report to every manager on the first "
              "day of each month.",
    "FR-003": "Administrators MUST be able to revoke a user's access immediately, ending all "
              "of that user's active sessions.",
}
COVERAGE_ROWS = [
    dk_jev.PlanRow("T001", "Phase 3", False, "Implement the CSV exporter for the monthly sales "
                   "report — `src/reports/export_csv.py`", False),
    dk_jev.PlanRow("T002", "Phase 3", False, "Write tests for the CSV exporter: header row, "
                   "quoting, empty month — `tests/test_export_csv.py`", False),
    dk_jev.PlanRow("T003", "Phase 4", False, "Add a scheduled job that emails the monthly sales "
                   "report to all managers on the 1st — `src/jobs/monthly_email.py`", False),
    dk_jev.PlanRow("T004", "Phase 5", False, "Document the export command in the user guide — "
                   "`docs/export.md`", False),
]


def test_coverage_finds_the_requirement_no_row_covers(jev: Metered) -> None:
    result = dk_jev.run_coverage(COVERAGE_ROWS, REQUIREMENTS, jev, dk_jev.Spend())
    reqs = result["requirements"]
    assert set(reqs) == set(REQUIREMENTS)
    for v in reqs.values():
        assert v["status"] in ("covered", "weak", "gap") and 0.0 <= v["covered"] <= 1.0
        assert 1 <= len(v["candidates"]) <= 3
    assert reqs["FR-003"]["status"] == "gap", reqs["FR-003"]
    assert reqs["FR-001"]["status"] != "gap", reqs["FR-001"]
    assert jev.calls == 2


# --- kinds --------------------------------------------------------------------------------------

KIND_ROWS = {
    "T101": ("docs", "Write the user guide chapter that explains the export command, with "
                     "examples — `docs/guide/export.md`"),
    "T102": ("test", "Write unit tests for the CSV exporter covering quoting, empty input and "
                     "unicode — `tests/test_export_csv.py`"),
    "T103": ("setup", "Add a GitHub Actions workflow that installs dependencies and runs lint "
                      "and the test suite on every pull request — `.github/workflows/ci.yml`"),
    "T104": ("code", "Implement the CSV exporter service that streams report rows to a file "
                     "and returns the row count — `src/reports/export_csv.py`"),
    "T105": ("docs", "Write an ADR recording why reports are exported as CSV rather than "
                     "Excel — `docs/adr/0007-csv-exports.md`"),
}


def test_kinds_for_unmistakable_rows(jev: Metered) -> None:
    rows = [dk_jev.PlanRow(tid, "Phase 3", False, text, False)
            for tid, (_, text) in KIND_ROWS.items()]
    kinds = dk_jev.run_kinds(rows, jev, dk_jev.Spend())
    assert jev.calls == 1
    for tid, (expected, _) in KIND_ROWS.items():
        assert kinds[tid]["kind"] == expected, (tid, kinds[tid])
        assert kinds[tid]["confidence"] >= dk_jev.KIND_MIN_CONFIDENCE, (tid, kinds[tid])
