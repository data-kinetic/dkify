"""Shared fixtures and capability gates for the dkify test suite."""
from __future__ import annotations

import os
from pathlib import Path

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


def make_fake_venv(root: Path, tools: tuple[str, ...] = ("ruff", "mypy", "pytest")) -> Path:
    """Stand in for a built `.dk/.venv` — the shared replacement for what used to be 15
    copy-pasted `(root / ".dk" / ".venv").mkdir(...)` calls across the suite.

    DK-OS-v3 fix round 1: `dkify check` FAILs a venv-bound gate (one that references
    `.dk/.venv`/`DK_VENV`, or runs through `gate-changed.sh`) whose tool is not an
    EXECUTABLE FILE at `$venv/bin/<tool>` — there is no PATH fallback for these gates
    (`pipeline.gates.venv_findings`). A bare `mkdir` only clears the "venv absent" finding;
    an otherwise-empty venv still fails as "missing tool". Every test that stands in for a
    real `setup-runtime.sh` build — because it's testing something else and just needs
    `dkify check` to stay quiet about gates — should use this, not a bare `mkdir`.
    """
    venv_bin = root / ".dk" / ".venv" / "bin"
    venv_bin.mkdir(parents=True, exist_ok=True)
    for tool in tools:
        binary = venv_bin / tool
        binary.write_text("#!/bin/sh\nexit 0\n")
        binary.chmod(0o755)
    return venv_bin.parent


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


# --- CI sharding: `pytest --shard=i/n` runs the i-th of n disjoint slices ----------------
#
# CI splits the engine suite across a matrix of shards per Python version (one job took
# 10-13 minutes). Round-robin over the SORTED node ids: deterministic across processes,
# xdist workers and Python versions, balanced by count, and the slices partition the suite
# exactly (tests/test_ci_shard.py). No plugin dependency.


def shard_select(nodeids: list[str], index: int, total: int) -> set[str]:
    """The node ids in shard `index` (1-based) of `total`."""
    if total < 1 or not 1 <= index <= total:
        raise ValueError(f"shard {index}/{total} is out of range")
    return {nodeid for rank, nodeid in enumerate(sorted(nodeids)) if rank % total == index - 1}


def pytest_addoption(parser):
    parser.addoption("--shard", default=None, metavar="I/N",
                     help="run only the I-th of N disjoint, deterministic slices of the suite")


def pytest_collection_modifyitems(config, items):
    spec = config.getoption("--shard")
    if not spec:
        return
    index, _, total = spec.partition("/")
    keep = shard_select([item.nodeid for item in items], int(index), int(total))
    deselected = [item for item in items if item.nodeid not in keep]
    items[:] = [item for item in items if item.nodeid in keep]
    config.hook.pytest_deselected(items=deselected)
