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

#: No background git housekeeping in test repos. A test that makes dozens of commits crosses
#: git's auto-gc threshold, gc detaches, and pytest's tmp_path teardown then races it —
#: `FileNotFoundError: maintenance.lock` / `bitmap-ref-tips_*` in rmtree, on whichever Python
#: job happens to be slowest. Set through git's env config so subprocesses inherit it too.
_git_config = {"gc.auto": "0", "gc.autoDetach": "false", "maintenance.auto": "false"}
_base = int(os.environ.get("GIT_CONFIG_COUNT", "0") or 0)
for _i, (_key, _value) in enumerate(_git_config.items(), start=_base):
    os.environ[f"GIT_CONFIG_KEY_{_i}"] = _key
    os.environ[f"GIT_CONFIG_VALUE_{_i}"] = _value
os.environ["GIT_CONFIG_COUNT"] = str(_base + len(_git_config))


@pytest.fixture()
def free_callback_port(monkeypatch) -> int:
    """Point the OAuth loopback listener at a free port for this test, and return it.

    The real default (8765) is fixed by the Clerk registration. Two xdist workers both
    binding it collided with "Port 8765 is already in use", and so does any local process
    that happens to hold it. The redirect URI follows the port, so nothing else moves.
    Modules that drive the listener opt in with `pytestmark = usefixtures(...)`.
    """
    import socket

    from dkify import oauth

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(oauth, "DEFAULT_REDIRECT_PORT", port)
    return port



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
