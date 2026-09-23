"""Shared fixtures and capability gates for the dkify test suite."""
from __future__ import annotations

import os

import pytest

#: Pin colour off before any test module imports dkify.
#:
#: Rich resolves colour ONCE and caches it: `Console.no_color` is read in `__init__`,
#: and `is_terminal` memoises the `FORCE_COLOR` verdict on first access. Every CLI
#: module here builds a `Console()` at import, so a monkeypatched fixture lands too
#: late — the decision is already made. Normalising at conftest import is early
#: enough, and makes the suite compare against the same bytes CI produces whatever
#: the developer's shell or coding-agent harness exports. Without it, a harness that
#: sets `FORCE_COLOR` turns ~30 prose assertions red for a reason the failure text
#: never mentions.
#:
#: This is test hygiene, NOT the product fix. `--json` must parse with colour forced
#: ON, which is what `test_json_output_is_colour_proof.py` asserts — in subprocesses
#: that set `FORCE_COLOR` for themselves, so they are unaffected by this block.
#: See issue #179.
os.environ.pop("FORCE_COLOR", None)
os.environ["NO_COLOR"] = "1"
os.environ["TERM"] = "dumb"

#: `dkify init` builds `.dk/.venv` by default (DK-OS PR 4) — a real `pip install`. Hundreds of
#: tests run `init`, in-process and as subprocesses, and none of them should touch the network,
#: so the default is off for the whole suite. `tests/test_init_runtime.py` clears it per test.
os.environ["DKIFY_SKIP_RUNTIME_SETUP"] = "1"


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
