"""Feature 833 reproduction: a gate that declares no `workers` asks the machine's gate budget for every slot.

Run from the worktree root: `uv run --frozen python .dk/specs/833-uncapped-gate-share/research/repro_uncapped.py`.
It uses a private DKIFY_HOME under the temp directory, never ~/.dk, and runs no gate command.
On f87126ed it prints `workers=None`, a grant of 4 of 4, and the second gate's TimeoutError.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ["DKIFY_HOME"] = tempfile.mkdtemp(prefix="dk-833-repro-")

from dkify import budget, gates  # noqa: E402  (after DKIFY_HOME is set)

cfg = {"gates": {"preset": "none", "budget": 4, "budget_timeout_s": 2,
                 "extra": [{"name": "e2e", "run": "true"}, {"name": "docs", "run": "true", "workers": 1}]}}
_, configured = gates.configured(Path(tempfile.mkdtemp(prefix="dk-833-project-")), cfg)
e2e, docs = configured
print(f"configured: e2e workers={e2e.workers!r}, docs workers={docs.workers!r}, budget={budget.size(cfg)}")
with budget.hold(cfg, e2e.name, e2e.workers, {}) as first:
    print(f"e2e (no workers) holds {int(first)} of {budget.size(cfg)} slots")
    try:
        with budget.hold(cfg, docs.name, docs.workers, {}) as second:
            print(f"docs (workers = 1) got {int(second)} slot(s) beside it")
    except TimeoutError as exc:
        print(f"docs (workers = 1): TimeoutError: {exc}")
