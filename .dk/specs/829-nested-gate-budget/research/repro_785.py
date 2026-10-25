"""#785 reproduction (planning evidence, red on origin/main f87126ed).

A nested `dkify task verify` runs inside an outer gate whose grant lives in ANOTHER gate-budget directory (another
DKIFY_HOME: a side-by-side install, a wrapper that sets DKIFY_HOME, or a test that sets its own). It inherits
DK_GATE_SLOT_PID naming its live ancestor, but that pid holds no slot in this budget, so today it queues behind
every other repository's gates, for up to budget_timeout_s, while the outer gate's timeout runs out silently.
Here this test process's parent stands in for the outer gate's dkify: alive, an ancestor, no slot in this budget.
"""

from __future__ import annotations

import os

from test_budget import cfg, holder  # noqa: F401  (the autouse _own_dk_home fixture comes with the module)
from test_budget import _own_dk_home  # noqa: F401

from dkify import budget


def test_a_nested_gate_inside_a_live_ancestors_grant_never_queues(holder) -> None:
    holder(1)  # another repository's gate holds the whole budget of this DKIFY_HOME
    outer = os.getppid()
    context = {"DK_GATE_SLOT_PID": str(outer), "DK_GATE_WORKERS": "2"}
    with budget.hold(cfg(1, timeout=2), "pytest", None, context) as got:  # main: TimeoutError after 2 s
        assert got >= 1 and got.holder == outer
