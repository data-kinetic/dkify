"""Run the vendored Jev gate's own tests in dkify's suite.

`templates/scripts/typesafe/test_dk_jev.py` ships to projects next to `dk_jev.py` (and
imports it as a sibling module), so it is the one copy of those tests. This module puts
that directory on `sys.path` and re-exports its tests (the planning commands', `test_dk_jev_plan.py`, and the launchers', `test_jev_gate.py` and `jev_run` within the former) for collection here. No network:
Jev is faked, and `typesafe_sdk` is imported nowhere unless a test fakes it.
"""

from __future__ import annotations

import sys
from pathlib import Path

VENDORED = Path(__file__).resolve().parents[1] / "templates" / "scripts" / "typesafe"
if str(VENDORED) not in sys.path:
    sys.path.insert(0, str(VENDORED))

from test_dk_jev import *  # noqa: E402,F401,F403
from test_dk_jev_plan import *  # noqa: E402,F401,F403
from test_jev_gate import *  # noqa: E402,F401,F403


def test_jev_kinds_are_dkds_implementer_kinds() -> None:
    """`dk_jev.py kinds` asks over exactly the kinds dkd can route (dkd cannot import dk_jev)."""
    import dk_jev
    from dkd.tasks import IMPLEMENTER_KINDS

    assert set(dk_jev.KIND_CRITERIA) == IMPLEMENTER_KINDS
