"""#414 review 4: the engine and dkd pick the same next rung, from the same rule.

Both call `retry_policy.retry_ladder`, ranked by the project's `.dk/models.yaml` tiers with
the shipped lane tiers as the fallback. Each fixture below runs through the ENGINE's
`next_target` (asked once per retry, the way `implement_task_escalating` asks) and dkd's
`retry_targets` (the ladder it walks), and the two must agree. No model is called.
"""

from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

from dkify.pipeline.escalation import next_target
from dkify.pipeline.retry_policy import lanes

SRC = Path(__file__).resolve().parents[1] / "templates" / "scaffold-distributor" / "src"
if importlib.util.find_spec("dkd") is None:
    sys.path.insert(0, str(SRC))

L = lanes()


def _rows(retier: dict[str, str]) -> dict:
    rows = copy.deepcopy(L.DEFAULT_LANES)
    alt = copy.deepcopy(rows["mid"])
    alt["dkd"]["id"] = "someone/mid-alt"
    rows["mid-alt"] = alt  # a project's own alias, tier mid, off every chain
    for name, tier in retier.items():
        rows[name]["tier"] = tier
    return rows


def _engine(root: Path, chain, used, kind, fallback, escalate_to) -> list[str]:
    out: list[str] = []
    current, tried = used, {used}
    while True:
        target, _why = next_target(chain, current, kind=kind, agent="claude",
                                   project_root=root, tried=tried, fallback=fallback,
                                   escalate_to=escalate_to if not out else None)
        if target is None:
            return out
        out.append(target)
        tried.add(target)
        current = target
        if escalate_to:
            return out


def _dkd(rows: dict, chain, used, kind, fallback, escalate_to) -> list[str]:
    from dkd.config import DistributorConfig
    from dkd.escalation import retry_targets
    from dkd.tasks import parse_tasks_md

    raw = yaml.safe_load((SRC.parents[1] / "scaffold" / "distributor.yaml").read_text())
    config = DistributorConfig.from_dict(raw, lanes=rows)
    marks = f"[kind:{kind}] [model:{used}]" + (f" [fallback:{fallback}]" if fallback else "")
    task = parse_tasks_md(f"- [ ] T001 {marks} Do the work — `src/a.py`\n", feature="x")[0]
    return retry_targets(task, config, tuple(chain), used, escalate_to=escalate_to)[0]


CASES = [
    # (chain, used, kind, fallback, escalate_to, retier, expected)
    (("fast", "mid"), "fast", "setup", None, None, {}, ["mid"]),
    (("mid", "premium"), "fast", "code", None, None, {}, ["mid", "premium"]),  # off-chain start
    (("docs", "mid", "premium"), "docs", "code", "premium", None, {}, ["premium"]),
    (("docs", "mid", "premium"), "docs", "code", "mid", None, {}, ["mid", "premium"]),
    (("docs", "mid", "premium"), "mid", "code", "docs", None, {}, ["premium"]),  # never down
    (("docs", "mid", "premium"), "docs", "code", "mid", "premium", {}, ["premium"]),  # flag
    (("mid", "premium"), "premium", "code", None, "mid", {}, []),  # --escalate-to down
    (("docs", "mid", "premium"), "mid-alt", "code", None, None, {}, ["premium"]),
    (("premium", "mid"), "mid", "code", None, None, {}, []),  # out of order: top of chain
    (("docs", "mid", "premium"), "docs", "code", None, None, {"docs": "mid"}, ["premium"]),
    (("mid", "premium"), "docs", "code", None, None, {"docs": "premium"}, []),  # retiered
]


@pytest.mark.parametrize("chain, used, kind, fallback, escalate_to, retier, expected", CASES)
def test_the_engine_and_dkd_climb_the_same_ladder(tmp_path, chain, used, kind, fallback,
                                                  escalate_to, retier, expected):
    rows = _rows(retier)
    (tmp_path / ".dk").mkdir()
    (tmp_path / ".dk/models.yaml").write_text(yaml.safe_dump({"models": rows}))
    engine = _engine(tmp_path, chain, used, kind, fallback, escalate_to)
    dkd = _dkd(rows, chain, used, kind, fallback, escalate_to)
    assert engine == dkd == expected


def test_dkd_ranks_by_the_projects_tiers():
    """Bugbot (dkd/escalation.py): dkd ranked by the shipped tiers only."""
    from dkd.config import DistributorConfig

    raw = yaml.safe_load((SRC.parents[1] / "scaffold" / "distributor.yaml").read_text())
    config = DistributorConfig.from_dict(raw, lanes=_rows({"docs": "premium"}))
    assert config.lane_tiers["docs"] == "premium"
    assert L.rank("docs", config.lane_tiers) == L.rank("premium")
