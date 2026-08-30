"""T223 + T224 — allocator classifier coverage and idempotence."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from dkd.allocator import (
    _classify_complexity,
    _classify_risk,
    allocate_feature,
    classify,
)
from dkd.config import DistributorConfig
from dkd.tasks import Task

REPO_ROOT = Path(__file__).resolve().parents[3]


def _config_with_rules(rules: list[dict]) -> DistributorConfig:
    raw = yaml.safe_load((REPO_ROOT / ".dk" / "distributor.yaml").read_text())
    raw["allocator"] = {"rules": rules, "min_description_chars": 8, "fallback_chars": 20}
    return DistributorConfig.from_dict(raw)


def _task(**overrides: object) -> Task:
    base: dict[str, object] = {
        "task_id": "T100",
        "feature": "x",
        "kind": "code",
        "phase_label": "Phase 3 — User Story (P1)",
        "parallelizable": False,
        "description": "Implement a thing in src/foo.py.",
        "file_paths": ("src/foo.py",),
    }
    base.update(overrides)
    return Task(**base)  # type: ignore[arg-type]


def test_complexity_low_for_one_path_short_desc() -> None:
    t = _task(description="Add helper", file_paths=("src/x.py",))
    assert _classify_complexity(t) == "low"


def test_complexity_high_for_many_paths() -> None:
    t = _task(file_paths=("a.py", "b.py", "c.py", "d.py", "e.py"))
    assert _classify_complexity(t) == "high"


def test_complexity_high_for_keyword() -> None:
    t = _task(description="bulk import migration across modules")
    assert _classify_complexity(t) == "high"


def test_risk_high_for_safety_path() -> None:
    t = _task(file_paths=("src/dkd/verify/safety.py",))
    assert _classify_risk(t) == "high"


def test_risk_low_for_tests_only() -> None:
    t = _task(file_paths=("tests/test_x.py", "tests/test_y.py"))
    assert _classify_risk(t) == "low"


def test_short_description_refused() -> None:
    cfg = _config_with_rules([])
    t = _task(description="hi")  # below min_description_chars=8
    c = classify(t, cfg)
    assert c.proposed_alias is None
    assert "min_description_chars" in c.reason


def test_fallback_to_default_for_generic_short_desc() -> None:
    cfg = _config_with_rules([])
    t = _task(description="add thing")  # >=8 chars but <20 and no thinking verb
    c = classify(t, cfg)
    assert c.proposed_alias == cfg.routes.default
    assert "routes.default" in c.reason


def test_first_matching_rule_wins() -> None:
    rules = [
        {"when": {"kind": "docs"}, "alias": "qwen-3.5-122b"},
        {"when": {"kind": "code"}, "alias": "deepseek-flash"},
        {"when": {}, "alias": "deepseek-pro"},
    ]
    cfg = _config_with_rules(rules)
    t = _task(kind="code", description="Implement a thing in src/foo.py")
    c = classify(t, cfg)
    assert c.proposed_alias == "deepseek-flash"


def test_path_contains_predicate() -> None:
    rules = [
        {"when": {"path_contains": ["safety"]}, "alias": "deepseek-pro"},
        {"when": {}, "alias": "deepseek-flash"},
    ]
    cfg = _config_with_rules(rules)
    # Description must clear fallback_chars=20 so rules are consulted.
    t = _task(
        file_paths=("src/dkd/verify/safety.py",),
        description="Add a static check for the safety surface and run it.",
    )
    c = classify(t, cfg)
    assert c.proposed_alias == "deepseek-pro"


def test_description_contains_thinking_verb_overrides_short_desc() -> None:
    cfg = _config_with_rules([])
    # 19 chars but contains "diagnose" — should NOT fall to default.
    t = _task(description="diagnose deadlock", file_paths=("src/x.py",))
    c = classify(t, cfg)
    # No rules → default. But the reason should NOT cite fallback_chars.
    assert "fallback_chars" not in c.reason


def test_unknown_alias_in_rule_rejected() -> None:
    with pytest.raises(Exception, match="unknown alias"):
        _config_with_rules([{"when": {}, "alias": "ghost-model"}])


# --- writer side ---


SAMPLE_TASKS = """\
# Tasks

## Phase 3 — US-1

- [ ] T010 [US1] Implement `src/foo.py` to do X.
- [ ] T011 [P] [model:qwen-coder-480b] Implement `src/bar.py` to do Y.
- [ ] T012 Refactor `src/baz.py` extracting helper.
"""


def test_write_markers_only_unmarked(tmp_path: Path) -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    p = tmp_path / "tasks.md"
    p.write_text(SAMPLE_TASKS, encoding="utf-8")
    _, modified = allocate_feature(p, cfg, feature="x")
    assert modified == 2  # T010 and T012 written; T011 preserved
    out = p.read_text(encoding="utf-8")
    # T010 and T012 got [model:deepseek-flash]; T011 still has its qwen marker.
    assert "T010 [model:deepseek-flash]" in out
    assert "T011 [P] [model:qwen-coder-480b]" in out
    assert "T012 [model:deepseek-flash]" in out


def test_write_markers_idempotent(tmp_path: Path) -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    p = tmp_path / "tasks.md"
    p.write_text(SAMPLE_TASKS, encoding="utf-8")
    allocate_feature(p, cfg, feature="x")
    first = p.read_bytes()
    allocate_feature(p, cfg, feature="x")
    second = p.read_bytes()
    assert first == second  # byte-identical second run


def test_force_overwrites_existing(tmp_path: Path) -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-pro"}])
    p = tmp_path / "tasks.md"
    p.write_text(SAMPLE_TASKS, encoding="utf-8")
    _, modified = allocate_feature(p, cfg, feature="x", force=True)
    assert modified == 3  # all three rewritten
    out = p.read_text(encoding="utf-8")
    assert "qwen-coder-480b" not in out  # old marker stripped
    assert out.count("[model:deepseek-pro]") == 3


def test_dry_run_makes_no_changes(tmp_path: Path) -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    p = tmp_path / "tasks.md"
    p.write_text(SAMPLE_TASKS, encoding="utf-8")
    before = p.read_bytes()
    classifications, modified = allocate_feature(p, cfg, feature="x", dry_run=True)
    assert modified == 0
    assert p.read_bytes() == before
    # but classifications still propose
    assert any(c.would_modify for c in classifications)


def test_writer_preserves_line_endings(tmp_path: Path) -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    p = tmp_path / "tasks.md"
    # Use CRLF line endings
    crlf = SAMPLE_TASKS.replace("\n", "\r\n")
    p.write_bytes(crlf.encode("utf-8"))
    allocate_feature(p, cfg, feature="x")
    out = p.read_bytes().decode("utf-8")
    assert "\r\n" in out  # endings preserved


def test_classification_skip_unclassifiable_records_no_modify() -> None:
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    t = _task(description="x")  # below min
    c = classify(t, cfg)
    assert c.would_modify is False


def test_writer_skips_rows_when_proposed_is_none(tmp_path: Path) -> None:
    """When classify() returns proposed_alias=None (e.g., too-short desc), the
    writer must leave the row untouched even if would_modify is False."""
    cfg = _config_with_rules([{"when": {}, "alias": "deepseek-flash"}])
    text = "## Phase 1\n- [ ] T001 hi\n"  # T001 desc 'hi' is < min_chars
    p = tmp_path / "tasks.md"
    p.write_text(text, encoding="utf-8")
    _, modified = allocate_feature(p, cfg, feature="x")
    assert modified == 0
    assert p.read_text(encoding="utf-8") == text
