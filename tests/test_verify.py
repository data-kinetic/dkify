"""Tests for the shared dk_runtime.verify engine (gate dispatch + cited-or-GAP + reconciliation).

Stdlib-only (no sqlalchemy/pandas), so it imports the vendored package directly.
"""
import re
import sys
from pathlib import Path

import pytest

RUNTIME_BASE = Path(__file__).resolve().parent.parent / "templates" / "scaffold-runtime-base"


@pytest.fixture
def verify(monkeypatch):
    monkeypatch.syspath_prepend(str(RUNTIME_BASE))
    for mod in list(sys.modules):
        if mod == "dk_runtime" or mod.startswith("dk_runtime."):
            del sys.modules[mod]
    import dk_runtime.verify as V
    return V


def test_substring_verify(verify):
    V = verify
    assert V.substring_verify(693, "FY24 product revenue of 693 million") is True
    assert V.substring_verify(700, "revenue of 693 million") is False
    assert V.substring_verify(1_234_567, "exactly 1,234,567 in sales") is True  # separators normalized


def test_money_tokens_and_near(verify):
    V = verify
    vals = [v for _, v in V.money_tokens("raise $6,500,000 at $52M post and $5.3M prior")]
    assert 6_500_000 in vals and 52_000_000 in vals and 5_300_000 in vals
    assert V.near(5_300_000, 5_300_000) and not V.near(6_500_000, 5_300_000)


def test_gate_dispatch_strings_are_blocks(verify):
    V = verify
    gates = {"strict": [lambda cfg: ["bad thing"]], "soft": [lambda cfg: [V.Finding(V.WARN, "minor")]]}
    ok, f = V.run_gate(gates, "strict", None)
    assert not ok and f[0].level == V.BLOCK
    ok, f = V.run_gate(gates, "soft", None)
    assert ok and f[0].level == V.WARN
    assert V.run_all(gates, None)[0] is False


def test_scan_superseded_with_allow_ctx(verify, tmp_path):
    V = verify
    p = tmp_path / "latest.md"
    p.write_text("raise $6,500,000\nlegacy $5,300,000 superseded\n")
    assert V.scan_superseded([p], [5_300_000.0], allow_ctx=re.compile("supersed", re.I), root=tmp_path) == []
    assert any(x.level == V.BLOCK for x in V.scan_superseded([p], [5_300_000.0], root=tmp_path))


def test_check_headlines_excludes_comp_context(verify, tmp_path):
    V = verify
    p = tmp_path / "latest.md"
    p.write_text("- Round post-money **$52,000,000**\n- Comp median post-money ≈ $40,000,000\n")
    pat = re.compile(r"[Rr]ound post[- ]?money \*\*\$([\d,]+)\*\*")
    assert V.check_headlines([p], [(pat, 52_000_000, "Post")], exclude_ctx=re.compile("median|comp|≈"), root=tmp_path) == []
    assert any(x.level == V.BLOCK for x in V.check_headlines([p], [(pat, 60_000_000, "Post")], root=tmp_path))


def test_check_entity_and_family(verify, tmp_path):
    V = verify
    (tmp_path / "valuation").mkdir()
    uf = tmp_path / "use-of-funds.md"
    uf.write_text("raise $6,500,000 into Data Kinetic Corp (12.5%)\n")
    pat = re.compile(r"into ([A-Z][\w .&-]+?) \(")
    assert V.check_entity(uf, "Data Kinetic Corp", pat, root=tmp_path) == []
    assert any(x.level == V.BLOCK for x in V.check_entity(uf, "Behavior Labs AI", pat, root=tmp_path))
    val = tmp_path / "valuation" / "latest.md"
    val.write_text("# Valuation\n")
    assert V.check_family(tmp_path, {"valuation/latest.md": "# Valuation"}) == []
    assert any(x.level == V.BLOCK for x in V.check_family(tmp_path, {"valuation/latest.md": "# Round options"}))


def test_facts_ledger_md(verify):
    V = verify
    md = V.facts_ledger_md(
        [{"key": "raise", "label": "Raise", "display": "$6,500,000", "source": "config", "runtime": "—"}],
        title="FACTS", intro="one true value per figure")
    assert "`raise`" in md and "$6,500,000" in md and md.startswith("# FACTS")
