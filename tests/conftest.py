"""Shared fixtures and capability gates for the dkify test suite."""
from __future__ import annotations

import pytest


def _delegated_execution_supported() -> bool:
    from dkify.execution.process_guard import supported
    return supported()


#: Delegated execution needs `PR_SET_CHILD_SUBREAPER` and pidfd, which exist only on
#: Linux. Gate on the capability rather than on `sys.platform`, so these still run
#: anywhere the primitives are present, and skip with a reason rather than failing on a
#: developer's macOS machine — where the failure says nothing about the code under test.
#:
#: Applied per test, not per module: several tests in `test_local_worker.py` monkeypatch
#: `check_support` to raise and assert the refusal, and those are exactly the ones worth
#: keeping alive on a host that lacks the capability. See issue #168.
requires_delegated_execution = pytest.mark.skipif(
    not _delegated_execution_supported(),
    reason="requires Linux subreaper (PR_SET_CHILD_SUBREAPER) and pidfd support",
)
